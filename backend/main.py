"""FastAPI backend for #10 Unified Alert Dashboard & Human Review Loop (port 8010)."""

import json
import uuid
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.config import (
    ALERT_SOURCES,
    APP_HOST,
    APP_PORT,
    FRONTEND_DIR,
    SCREENSHOT_DIR,
    STATUS_LABELS,
)
from backend.database import (
    get_conn,
    get_review_actions,
    get_settings,
    init_db,
    now_str,
    record_review_action,
    serialize_alert,
    today_str,
    update_settings,
)
from backend.models import (
    AlertIngestRequest,
    ReportGenerateRequest,
    ReviewActionRequest,
    SettingsUpdateRequest,
)
from backend.report_service import (
    aggregate_daily_data,
    generate_and_archive_report,
    validate_local_ai_endpoint,
)
from backend.seed_data import generate_alert_screenshot, seed_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    seed_database()
    yield


app = FastAPI(
    title="江岸区统一预警看板与人工复核闭环 API",
    description="汇聚 #01-#09 公共安全视觉提示，提供地图-列表-截图三者联动、人工复核审计闭环与自动值班日报（100%本地离线，零人脸识别）。",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check() -> Dict[str, Any]:
    return {
        "status": "ok",
        "service": "unified-alert-dashboard",
        "port": APP_PORT,
        "offline_mode": True,
        "face_recognition": False,
        "auto_disposition": False,
        "server_time": now_str(),
    }


@app.get("/api/bootstrap")
def get_bootstrap() -> Dict[str, Any]:
    settings = get_settings()
    cameras = _query_cameras(date=None, include_module_08=settings["module_08_enabled"])
    with get_conn() as conn:
        date_rows = conn.execute(
            "SELECT DISTINCT substr(triggered_at, 1, 10) AS d FROM alerts ORDER BY d DESC LIMIT 14"
        ).fetchall()
    dates = [r["d"] for r in date_rows]
    if today_str() not in dates:
        dates.insert(0, today_str())
    return {
        "today": today_str(),
        "available_dates": dates,
        "sources": list(ALERT_SOURCES.values()),
        "status_labels": STATUS_LABELS,
        "settings": settings,
        "cameras": cameras,
        "compliance": {
            "offline_only": True,
            "face_recognition": False,
            "identity_matching": False,
            "human_review_required": True,
        },
    }


def _query_cameras(
    date: Optional[str] = None,
    include_module_08: Optional[bool] = None,
) -> List[Dict[str, Any]]:
    settings = get_settings()
    show_08 = settings["module_08_enabled"] if include_module_08 is None else include_module_08

    with get_conn() as conn:
        cam_rows = conn.execute("SELECT * FROM cameras ORDER BY camera_id ASC").fetchall()
        where = ["1=1"]
        params: List[Any] = []
        if date:
            where.append("substr(triggered_at, 1, 10) = ?")
            params.append(date)
        if not show_08:
            where.append("source_code != '08'")
        alert_rows = conn.execute(
            f"""
            SELECT camera_id, status, severity, COUNT(*) AS cnt
            FROM alerts
            WHERE {' AND '.join(where)}
            GROUP BY camera_id, status, severity
            """,
            params,
        ).fetchall()

    stats_by_cam: Dict[str, Dict[str, int]] = {}
    for r in alert_rows:
        cid = r["camera_id"]
        st = stats_by_cam.setdefault(
            cid,
            {"total": 0, "pending": 0, "confirmed": 0, "false_positive": 0, "resolved": 0, "high_pending": 0},
        )
        cnt = r["cnt"]
        st["total"] += cnt
        if r["status"] in st:
            st[r["status"]] += cnt
        if r["status"] == "pending" and r["severity"] == "high":
            st["high_pending"] += cnt

    result = []
    for c in cam_rows:
        st = stats_by_cam.get(
            c["camera_id"],
            {"total": 0, "pending": 0, "confirmed": 0, "false_positive": 0, "resolved": 0, "high_pending": 0},
        )
        result.append(
            {
                "camera_id": c["camera_id"],
                "name": c["name"],
                "zone": c["zone"],
                "landmark": c["landmark"],
                "map_x": c["map_x"],
                "map_y": c["map_y"],
                "status": c["status"],
                "fov_angle": c["fov_angle"],
                "description": c["description"],
                "counts": st,
            }
        )
    return result


@app.get("/api/cameras")
def list_cameras(
    date: Optional[str] = Query(default=None),
    include_module_08: Optional[bool] = Query(default=None),
) -> List[Dict[str, Any]]:
    return _query_cameras(date=date, include_module_08=include_module_08)


@app.get("/api/alerts")
def list_alerts(
    camera_id: Optional[str] = Query(default=None),
    source_code: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    date: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    include_module_08: Optional[bool] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
) -> Dict[str, Any]:
    settings = get_settings()
    show_08 = settings["module_08_enabled"] if include_module_08 is None else include_module_08

    where = ["1=1"]
    params: List[Any] = []
    if camera_id:
        where.append("a.camera_id = ?")
        params.append(camera_id)
    if source_code:
        code = source_code.strip().lstrip("#").zfill(2)
        where.append("a.source_code = ?")
        params.append(code)
    elif not show_08:
        where.append("a.source_code != '08'")
    if status:
        where.append("a.status = ?")
        params.append(status)
    if severity:
        where.append("a.severity = ?")
        params.append(severity)
    if date:
        where.append("substr(a.triggered_at, 1, 10) = ?")
        params.append(date)
    if q:
        like = f"%{q.strip()}%"
        where.append("(a.title LIKE ? OR a.summary LIKE ? OR a.alert_id LIKE ? OR c.name LIKE ?)")
        params.extend([like, like, like, like])

    sql = f"""
        SELECT a.*, c.name AS camera_name, c.zone AS camera_zone,
               c.landmark AS camera_landmark, c.map_x, c.map_y
        FROM alerts a
        LEFT JOIN cameras c ON a.camera_id = c.camera_id
        WHERE {' AND '.join(where)}
        ORDER BY
            CASE a.status WHEN 'pending' THEN 0 WHEN 'confirmed' THEN 1 WHEN 'resolved' THEN 2 ELSE 3 END,
            a.triggered_at DESC
        LIMIT ?
    """
    params.append(limit)

    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()

    items = [serialize_alert(r) for r in rows]
    summary = {
        "total": len(items),
        "pending": sum(1 for x in items if x["status"] == "pending"),
        "confirmed": sum(1 for x in items if x["status"] == "confirmed"),
        "false_positive": sum(1 for x in items if x["status"] == "false_positive"),
        "resolved": sum(1 for x in items if x["status"] == "resolved"),
    }
    return {"items": items, "summary": summary}


@app.get("/api/alerts/{alert_id}")
def get_alert_detail(alert_id: str) -> Dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT a.*, c.name AS camera_name, c.zone AS camera_zone,
                   c.landmark AS camera_landmark, c.map_x, c.map_y
            FROM alerts a
            LEFT JOIN cameras c ON a.camera_id = c.camera_id
            WHERE a.alert_id = ?
            """,
            (alert_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"未找到提示记录: {alert_id}")
    actions = get_review_actions(alert_id)
    return serialize_alert(row, actions=actions)


@app.post("/api/alerts/ingest", status_code=201)
def ingest_alert(payload: AlertIngestRequest) -> Dict[str, Any]:
    """Unified REST ingest endpoint for #01-#09 public safety visual AI sources."""
    with get_conn() as conn:
        cam = conn.execute(
            "SELECT camera_id, name FROM cameras WHERE camera_id = ?",
            (payload.camera_id,),
        ).fetchone()
    if not cam:
        raise HTTPException(status_code=400, detail=f"未知摄像头点位: {payload.camera_id}")

    triggered_at = payload.triggered_at or now_str()
    date_tag = triggered_at[:10].replace("-", "")
    short_uid = uuid.uuid4().hex[:6].upper()
    alert_id = f"ALT-{date_tag}-{short_uid}"
    src = ALERT_SOURCES[payload.source_code]

    screenshot_path = payload.screenshot_path
    if not screenshot_path:
        fname = generate_alert_screenshot(
            alert_id=alert_id,
            source_code=payload.source_code,
            camera_id=payload.camera_id,
            camera_name=cam["name"],
            title=payload.title,
            triggered_at=triggered_at,
            confidence=payload.confidence,
        )
        screenshot_path = f"/screenshots/{fname}"

    meta = dict(payload.metadata or {})
    meta.setdefault("face_recognition", False)
    meta.setdefault("auto_disposition", False)
    meta["ingested_via"] = "POST /api/alerts/ingest"

    ts = now_str()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO alerts(
                alert_id, source_code, source_name, camera_id, title, summary,
                severity, confidence, status, screenshot_path, triggered_at,
                metadata_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)
            """,
            (
                alert_id,
                payload.source_code,
                src["name"],
                payload.camera_id,
                payload.title,
                payload.summary,
                payload.severity,
                payload.confidence,
                screenshot_path,
                triggered_at,
                json.dumps(meta, ensure_ascii=False),
                ts,
                ts,
            ),
        )
    return get_alert_detail(alert_id)


@app.post("/api/alerts/{alert_id}/review")
def submit_review_action(alert_id: str, payload: ReviewActionRequest) -> Dict[str, Any]:
    """Record a human review decision (confirmed / false_positive / resolved) with immutable audit log."""
    try:
        action_rec = record_review_action(
            alert_id=alert_id,
            to_status=payload.action,
            operator_id=payload.operator_id.strip(),
            note=payload.note.strip(),
            disposal_measure=(payload.disposal_measure or "").strip(),
        )
    except KeyError:
        raise HTTPException(status_code=404, detail=f"未找到提示记录: {alert_id}")

    detail = get_alert_detail(alert_id)
    return {"action": action_rec, "alert": detail}


@app.get("/api/settings")
def api_get_settings() -> Dict[str, Any]:
    return get_settings()


@app.patch("/api/settings")
def api_update_settings(payload: SettingsUpdateRequest) -> Dict[str, Any]:
    updates: Dict[str, Any] = {}
    if payload.module_08_enabled is not None:
        updates["module_08_enabled"] = payload.module_08_enabled
    if payload.ai_polish_enabled is not None:
        updates["ai_polish_enabled"] = payload.ai_polish_enabled
    if payload.ai_local_endpoint is not None:
        try:
            updates["ai_local_endpoint"] = validate_local_ai_endpoint(payload.ai_local_endpoint)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    if payload.ai_local_model is not None:
        updates["ai_local_model"] = payload.ai_local_model.strip()
    if payload.default_operator_id is not None:
        updates["default_operator_id"] = payload.default_operator_id.strip()
    return update_settings(updates)


@app.get("/api/reports/preview")
def preview_daily_report(
    report_date: Optional[str] = Query(default=None),
    include_disabled_modules: bool = Query(default=False),
) -> Dict[str, Any]:
    target_date = report_date or today_str()
    return aggregate_daily_data(
        report_date=target_date,
        include_disabled_modules=include_disabled_modules,
    )


@app.post("/api/reports/generate", status_code=201)
def create_daily_report(payload: ReportGenerateRequest) -> Dict[str, Any]:
    return generate_and_archive_report(
        report_date=payload.report_date,
        operator_id=payload.operator_id,
        use_ai_polish=payload.use_ai_polish,
        include_disabled_modules=payload.include_disabled_modules,
    )


@app.get("/api/reports")
def list_daily_reports(limit: int = Query(default=20, ge=1, le=100)) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT report_id, report_date, generated_by, generated_at,
                   ai_polished, ai_status_note, summary_json
            FROM daily_reports
            ORDER BY report_id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    items = []
    for r in rows:
        summary = json.loads(r["summary_json"] or "{}")
        items.append(
            {
                "report_id": r["report_id"],
                "report_date": r["report_date"],
                "generated_by": r["generated_by"],
                "generated_at": r["generated_at"],
                "ai_polished": bool(r["ai_polished"]),
                "ai_status_note": r["ai_status_note"],
                "total_alerts": summary.get("total_alerts", 0),
                "review_rate_pct": summary.get("review_rate_pct", 0.0),
                "resolved_count": summary.get("resolved_count", 0),
            }
        )
    return items


@app.get("/api/reports/{report_id}/export")
def export_daily_report(
    report_id: int,
    fmt: str = Query(default="md", pattern="^(md|csv|html)$"),
) -> Response:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT report_date, markdown_content, csv_content, html_content FROM daily_reports WHERE report_id = ?",
            (report_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"未找到存档日报 #{report_id}")

    date_str = row["report_date"]
    if fmt == "md":
        return PlainTextResponse(
            content=row["markdown_content"],
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="duty_report_{date_str}_{report_id}.md"'},
        )
    if fmt == "csv":
        # UTF-8 with BOM for seamless Excel opening on Windows
        return Response(
            content=("\ufeff" + row["csv_content"]).encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="duty_report_{date_str}_{report_id}.csv"'},
        )
    return Response(
        content=row["html_content"].encode("utf-8"),
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="duty_report_{date_str}_{report_id}.html"'},
    )


# Mount static directories (100% local offline)
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/screenshots", StaticFiles(directory=str(SCREENSHOT_DIR)), name="screenshots")

if (FRONTEND_DIR / "css").exists():
    app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
if (FRONTEND_DIR / "js").exists():
    app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")


@app.get("/")
def serve_index() -> FileResponse:
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Frontend index.html not found")
    return FileResponse(str(index_path))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host=APP_HOST, port=APP_PORT, reload=False)
