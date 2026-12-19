"""Automated Daily Duty Report aggregation, export (Markdown/CSV/HTML), and local-only optional AI polish."""

import csv
import html
import io
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from backend.config import (
    ALERT_SOURCES,
    ALLOWED_LOCAL_AI_HOSTS,
    DEFAULT_LOCAL_AI_ENDPOINT,
    STATUS_LABELS,
)
from backend.database import get_conn, get_settings, now_str


def _parse_dt(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(ts[:19], fmt)
        except ValueError:
            continue
    return None


def validate_local_ai_endpoint(endpoint: str) -> str:
    """Hard code-level guardrail: strictly allow 127.0.0.1 / localhost only."""
    parsed = urlparse(endpoint.strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError("本地 AI 接口仅允许 http/https 协议")
    if parsed.hostname not in ALLOWED_LOCAL_AI_HOSTS:
        raise ValueError(
            f"红线拦截：严禁连接非本机地址 ({parsed.hostname})！仅允许 127.0.0.1 / localhost。"
        )
    return endpoint.strip()


def _try_local_ai_polish(
    report_date: str,
    stats: Dict[str, Any],
    endpoint: str,
    model: str,
) -> Tuple[bool, str, str]:
    """Attempt optional local-only 127.0.0.1 LLM summary polish; degrade smoothly if offline."""
    try:
        safe_url = validate_local_ai_endpoint(endpoint)
    except ValueError as exc:
        return False, str(exc), ""

    prompt = (
        f"你是江岸区公安分局指挥中心值班文秘助手。请根据以下 {report_date} 的离线统计数据，"
        f"用 120 字以内输出客观、简练的值班综述（严格遵守：所有AI识别仅为提示，人工复核闭环，"
        f"不含任何个人身份信息）："
        f"总提示 {stats['total_alerts']} 条，已复核 {stats['reviewed_count']} 条（复核率 {stats['review_rate_pct']}%），"
        f"已确认 {stats['confirmed_count']} 条，误报 {stats['false_positive_count']} 条，已处置 {stats['resolved_count']} 条，"
        f"待复核 {stats['pending_count']} 条，平均首响耗时 {stats['avg_first_review_min']} 分钟。"
    )
    try:
        with httpx.Client(timeout=2.5) as client:
            resp = client.post(
                safe_url,
                json={"model": model, "prompt": prompt, "stream": False},
            )
            if resp.status_code == 200:
                data = resp.json()
                text = (data.get("response") or data.get("text") or "").strip()
                if text:
                    return True, f"已使用本机模型 ({model} @ 127.0.0.1) 完成离线润色", text
        return False, "本机推理服务返回空结果，已平滑降级为离线标准汇总模板（0 云端上传）", ""
    except Exception:
        return False, "本机 127.0.0.1 推理服务未启动，已平滑降级为离线标准汇总模板（0 云端上传）", ""


def aggregate_daily_data(
    report_date: str,
    include_disabled_modules: bool = False,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Aggregate real SQLite alert & review_action data for a given date."""
    settings = get_settings(db_path)
    module_08_enabled = settings["module_08_enabled"]

    sql = """
        SELECT a.*, c.name AS camera_name, c.zone AS camera_zone, c.landmark AS camera_landmark,
               (SELECT COUNT(*) FROM review_actions ra WHERE ra.alert_id = a.alert_id) AS action_count
        FROM alerts a
        LEFT JOIN cameras c ON a.camera_id = c.camera_id
        WHERE substr(a.triggered_at, 1, 10) = ?
    """
    params: List[Any] = [report_date]
    if not include_disabled_modules and not module_08_enabled:
        sql += " AND a.source_code != '08'"
    sql += " ORDER BY a.triggered_at ASC"

    with get_conn(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()

    total = len(rows)
    counts = {"pending": 0, "confirmed": 0, "false_positive": 0, "resolved": 0}
    by_source_map: Dict[str, Dict[str, Any]] = {}
    for code, meta in ALERT_SOURCES.items():
        by_source_map[code] = {
            "source_code": code,
            "short_name": meta["short_name"],
            "source_name": meta["name"],
            "category": meta["category"],
            "total": 0,
            "pending": 0,
            "confirmed": 0,
            "false_positive": 0,
            "resolved": 0,
        }

    cam_counter: Dict[str, Dict[str, Any]] = {}
    first_review_mins: List[float] = []
    resolution_mins: List[float] = []
    details: List[Dict[str, Any]] = []

    for r in rows:
        st = r["status"]
        if st in counts:
            counts[st] += 1
        sc = r["source_code"]
        if sc in by_source_map:
            by_source_map[sc]["total"] += 1
            if st in by_source_map[sc]:
                by_source_map[sc][st] += 1

        cid = r["camera_id"]
        if cid not in cam_counter:
            cam_counter[cid] = {
                "camera_id": cid,
                "camera_name": r["camera_name"] or cid,
                "landmark": r["camera_landmark"] or "",
                "zone": r["camera_zone"] or "",
                "total": 0,
                "pending": 0,
                "resolved": 0,
            }
        cam_counter[cid]["total"] += 1
        if st == "pending":
            cam_counter[cid]["pending"] += 1
        elif st == "resolved":
            cam_counter[cid]["resolved"] += 1

        t_trig = _parse_dt(r["triggered_at"])
        t_rev = _parse_dt(r["first_reviewed_at"])
        t_res = _parse_dt(r["resolved_at"])
        if t_trig and t_rev and t_rev >= t_trig:
            first_review_mins.append((t_rev - t_trig).total_seconds() / 60.0)
        if t_trig and t_res and t_res >= t_trig:
            resolution_mins.append((t_res - t_trig).total_seconds() / 60.0)

        details.append(
            {
                "alert_id": r["alert_id"],
                "triggered_at": r["triggered_at"],
                "source_code": sc,
                "source_short_name": ALERT_SOURCES.get(sc, {}).get("short_name", f"#{sc}"),
                "camera_id": cid,
                "camera_name": r["camera_name"] or cid,
                "title": r["title"],
                "severity": r["severity"],
                "status": st,
                "status_label": STATUS_LABELS.get(st, st),
                "last_operator_id": r["last_operator_id"] or "-",
                "last_note": r["last_note"] or "-",
                "action_count": r["action_count"],
            }
        )

    reviewed = counts["confirmed"] + counts["false_positive"] + counts["resolved"]
    valid_confirmed_pool = counts["confirmed"] + counts["resolved"]
    review_rate = round((reviewed / total * 100.0), 1) if total else 0.0
    false_positive_rate = round((counts["false_positive"] / reviewed * 100.0), 1) if reviewed else 0.0
    resolved_rate = round((counts["resolved"] / valid_confirmed_pool * 100.0), 1) if valid_confirmed_pool else 0.0
    overall_resolved_rate = round((counts["resolved"] / total * 100.0), 1) if total else 0.0

    avg_first = round(sum(first_review_mins) / len(first_review_mins), 1) if first_review_mins else 0.0
    avg_res = round(sum(resolution_mins) / len(resolution_mins), 1) if resolution_mins else 0.0

    hotspots = sorted(cam_counter.values(), key=lambda x: (-x["total"], x["camera_id"]))[:5]
    by_source = [by_source_map[k] for k in sorted(by_source_map.keys())]

    return {
        "report_date": report_date,
        "total_alerts": total,
        "pending_count": counts["pending"],
        "confirmed_count": counts["confirmed"],
        "false_positive_count": counts["false_positive"],
        "resolved_count": counts["resolved"],
        "reviewed_count": reviewed,
        "review_rate_pct": review_rate,
        "false_positive_rate_pct": false_positive_rate,
        "resolved_rate_pct": resolved_rate,
        "overall_resolved_rate_pct": overall_resolved_rate,
        "avg_first_review_min": avg_first,
        "avg_resolution_min": avg_res,
        "by_source": by_source,
        "hotspot_cameras": hotspots,
        "details": details,
        "module_08_included": include_disabled_modules or module_08_enabled,
    }


def render_markdown(stats: Dict[str, Any], generated_by: str, generated_at: str, ai_text: str, ai_note: str) -> str:
    lines = [
        f"# 江岸区公安分局 · 统一预警看板值班日报（{stats['report_date']}）",
        "",
        f"> 生成时间：`{generated_at}` | 值班员：`{generated_by}` | 运行模式：`100% 本地离线 · 人工复核闭环 · 零人脸/零身份信息`",
        "",
        "## 一、核心指标总览",
        "",
        "| 指标项 | 数值 | 说明 |",
        "| :--- | :---: | :--- |",
        f"| 当日提示总量 | **{stats['total_alerts']}** 条 | 覆盖 #01-#09 公共安全视觉提示源 |",
        f"| 已人工复核 | **{stats['reviewed_count']}** 条（{stats['review_rate_pct']}%） | 确认 {stats['confirmed_count']} + 误报 {stats['false_positive_count']} + 已处置 {stats['resolved_count']} |",
        f"| 待复核提示 | **{stats['pending_count']}** 条 | 仍需值班席人工确认 |",
        f"| 误报率（占已复核） | **{stats['false_positive_rate_pct']}%** | 误报 {stats['false_positive_count']} 条，已归档供模型调优 |",
        f"| 有效告警处置闭环率 | **{stats['resolved_rate_pct']}%** | 已处置 {stats['resolved_count']} / 有效确认池 {stats['confirmed_count'] + stats['resolved_count']} |",
        f"| 平均首次复核耗时 | **{stats['avg_first_review_min']}** 分钟 | 从提示触发至首次人工复核 |",
        f"| 平均处置闭环耗时 | **{stats['avg_resolution_min']}** 分钟 | 从提示触发至标记“已处置” |",
        "",
    ]

    lines.append("## 二、值班综述")
    lines.append("")
    if ai_text:
        lines.append(ai_text)
        lines.append("")
        lines.append(f"*（润色状态：{ai_note}）*")
    else:
        top_cam = stats["hotspot_cameras"][0]["camera_name"] if stats["hotspot_cameras"] else "无"
        lines.append(
            f"{stats['report_date']} 共汇聚各类安全提示 **{stats['total_alerts']}** 条，已完成人工复核 "
            f"**{stats['reviewed_count']}** 条（复核率 {stats['review_rate_pct']}%），其中已处置闭环 "
            f"**{stats['resolved_count']}** 条、确认为误报 **{stats['false_positive_count']}** 条、"
            f"尚有 **{stats['pending_count']}** 条待复核。高发点位集中在 **{top_cam}** 等重点区域，"
            f"平均首次复核耗时 {stats['avg_first_review_min']} 分钟。所有提示均严格执行人工复核机制，未自动定性或处置。"
        )
        if ai_note:
            lines.append("")
            lines.append(f"*（{ai_note}）*")
    lines.append("")

    lines.append("## 三、分模块（#01-#09）提示统计")
    lines.append("")
    lines.append("| 模块 | 类别 | 总量 | 待复核 | 已确认 | 误报 | 已处置 |")
    lines.append("| :--- | :--- | :---: | :---: | :---: | :---: | :---: |")
    for s in stats["by_source"]:
        lines.append(
            f"| {s['short_name']} | {s['category']} | {s['total']} | {s['pending']} | "
            f"{s['confirmed']} | {s['false_positive']} | {s['resolved']} |"
        )
    lines.append("")

    lines.append("## 四、高发点位排行（Top 5）")
    lines.append("")
    lines.append("| 排名 | 点位编号 | 点位名称 | 所属片区 | 提示数 | 待复核 | 已处置 |")
    lines.append("| :---: | :--- | :--- | :--- | :---: | :---: | :---: |")
    for idx, c in enumerate(stats["hotspot_cameras"], start=1):
        lines.append(
            f"| {idx} | {c['camera_id']} | {c['camera_name']} | {c['zone']} | "
            f"{c['total']} | {c['pending']} | {c['resolved']} |"
        )
    lines.append("")

    lines.append("## 五、处置明细台账（可追溯）")
    lines.append("")
    lines.append("| 提示编号 | 触发时间 | 来源模块 | 点位 | 标题 | 当前状态 | 复核员 | 最新说明 |")
    lines.append("| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :--- |")
    for d in stats["details"]:
        note_clean = d["last_note"].replace("|", "｜").replace("\n", " ")
        lines.append(
            f"| {d['alert_id']} | {d['triggered_at']} | {d['source_short_name']} | {d['camera_name']} | "
            f"{d['title']} | {d['status_label']} | {d['last_operator_id']} | {note_clean} |"
        )
    lines.append("")
    return "\n".join(lines)


def render_csv(stats: Dict[str, Any]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["提示编号", "触发时间", "模块编号", "来源模块", "点位编号", "点位名称", "提示标题", "优先级", "当前状态", "最后操作员", "处置说明", "审计记录数"]
    )
    for d in stats["details"]:
        writer.writerow(
            [
                d["alert_id"],
                d["triggered_at"],
                f"#{d['source_code']}",
                d["source_short_name"],
                d["camera_id"],
                d["camera_name"],
                d["title"],
                d["severity"],
                d["status_label"],
                d["last_operator_id"],
                d["last_note"],
                d["action_count"],
            ]
        )
    return buf.getvalue()


def render_html(stats: Dict[str, Any], generated_by: str, generated_at: str, ai_text: str, ai_note: str) -> str:
    """Generate a self-contained, offline-printable HTML duty report (zero external CDN)."""
    esc = html.escape
    summary_text = ai_text or (
        f"{stats['report_date']} 共汇聚安全提示 {stats['total_alerts']} 条，已人工复核 {stats['reviewed_count']} 条"
        f"（复核率 {stats['review_rate_pct']}%），已处置闭环 {stats['resolved_count']} 条，"
        f"误报 {stats['false_positive_count']} 条，待复核 {stats['pending_count']} 条，"
        f"平均首次复核耗时 {stats['avg_first_review_min']} 分钟。"
    )
    source_rows = "".join(
        f"<tr><td>{esc(s['short_name'])}</td><td>{esc(s['category'])}</td>"
        f"<td>{s['total']}</td><td>{s['pending']}</td><td>{s['confirmed']}</td>"
        f"<td>{s['false_positive']}</td><td>{s['resolved']}</td></tr>"
        for s in stats["by_source"]
    )
    detail_rows = "".join(
        f"<tr><td>{esc(d['alert_id'])}</td><td>{esc(d['triggered_at'])}</td>"
        f"<td>{esc(d['source_short_name'])}</td><td>{esc(d['camera_name'])}</td>"
        f"<td>{esc(d['title'])}</td><td>{esc(d['status_label'])}</td>"
        f"<td>{esc(d['last_operator_id'])}</td><td>{esc(d['last_note'])}</td></tr>"
        for d in stats["details"]
    )
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>江岸区统一预警看板值班日报 - {esc(stats['report_date'])}</title>
<style>
  body {{ font-family: "Microsoft YaHei", "PingFang SC", sans-serif; color: #0f172a; margin: 28px; line-height: 1.6; }}
  h1 {{ font-size: 22px; margin-bottom: 4px; color: #0f172a; }}
  .meta {{ color: #475569; font-size: 13px; margin-bottom: 20px; border-bottom: 2px solid #2563eb; padding-bottom: 10px; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 20px; }}
  .kpi {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 8px; padding: 12px; }}
  .kpi .label {{ font-size: 12px; color: #64748b; }}
  .kpi .val {{ font-size: 22px; font-weight: 700; color: #1e293b; }}
  .box {{ background: #eff6ff; border-left: 4px solid #2563eb; padding: 12px 16px; border-radius: 4px; margin-bottom: 20px; }}
  table {{ width: 100%; border-collapse: collapse; margin-bottom: 22px; font-size: 13px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 7px 10px; text-align: left; }}
  th {{ background: #f1f5f9; color: #1e293b; }}
  h2 {{ font-size: 16px; margin: 18px 0 8px; color: #1e3a8a; }}
  .footer {{ font-size: 12px; color: #64748b; margin-top: 24px; text-align: center; }}
</style>
</head>
<body>
  <h1>江岸区公安分局 · 统一预警看板值班日报（{esc(stats['report_date'])}）</h1>
  <div class="meta">
    生成时间：{esc(generated_at)} &nbsp;|&nbsp; 值班员：{esc(generated_by)} &nbsp;|&nbsp;
    合规声明：100% 本地离线运行 · 纯人工复核提示闭环 · 零人脸识别与身份信息
  </div>
  <div class="kpi-grid">
    <div class="kpi"><div class="label">当日提示总量</div><div class="val">{stats['total_alerts']}</div></div>
    <div class="kpi"><div class="label">人工复核率</div><div class="val">{stats['review_rate_pct']}%</div></div>
    <div class="kpi"><div class="label">误报率（占已复核）</div><div class="val">{stats['false_positive_rate_pct']}%</div></div>
    <div class="kpi"><div class="label">有效处置闭环率</div><div class="val">{stats['resolved_rate_pct']}%</div></div>
  </div>
  <div class="box">
    <strong>值班综述：</strong>{esc(summary_text)}
    {f'<div style="margin-top:6px;font-size:12px;color:#475569;">{esc(ai_note)}</div>' if ai_note else ''}
  </div>
  <h2>一、分模块（#01-#09）提示统计</h2>
  <table>
    <thead><tr><th>模块</th><th>类别</th><th>总量</th><th>待复核</th><th>已确认</th><th>误报</th><th>已处置</th></tr></thead>
    <tbody>{source_rows}</tbody>
  </table>
  <h2>二、处置明细台账（全量可追溯）</h2>
  <table>
    <thead><tr><th>提示编号</th><th>触发时间</th><th>模块</th><th>点位</th><th>提示标题</th><th>状态</th><th>复核员</th><th>最新说明</th></tr></thead>
    <tbody>{detail_rows}</tbody>
  </table>
  <div class="footer">本报告由本地 SQLite 数据库实时聚合导出 · 无第三方云端上传</div>
</body>
</html>"""


def generate_and_archive_report(
    report_date: str,
    operator_id: str = "ZB-01",
    use_ai_polish: bool = False,
    include_disabled_modules: bool = False,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Compute, archive into SQLite daily_reports, and return complete report payload."""
    settings = get_settings(db_path)
    stats = aggregate_daily_data(
        report_date=report_date,
        include_disabled_modules=include_disabled_modules,
        db_path=db_path,
    )
    generated_at = now_str()

    ai_polished = False
    ai_note = ""
    ai_text = ""
    if use_ai_polish:
        ai_polished, ai_note, ai_text = _try_local_ai_polish(
            report_date=report_date,
            stats=stats,
            endpoint=settings.get("ai_local_endpoint", DEFAULT_LOCAL_AI_ENDPOINT),
            model=settings.get("ai_local_model", "qwen2.5:7b"),
        )

    md_content = render_markdown(stats, operator_id, generated_at, ai_text, ai_note)
    csv_content = render_csv(stats)
    html_content = render_html(stats, operator_id, generated_at, ai_text, ai_note)

    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO daily_reports(
                report_date, generated_by, generated_at, ai_polished, ai_status_note,
                summary_json, markdown_content, html_content, csv_content
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                report_date,
                operator_id,
                generated_at,
                1 if ai_polished else 0,
                ai_note,
                json.dumps(stats, ensure_ascii=False),
                md_content,
                html_content,
                csv_content,
            ),
        )
        report_id = cur.lastrowid

    return {
        "report_id": report_id,
        "report_date": report_date,
        "generated_by": operator_id,
        "generated_at": generated_at,
        "ai_polished": ai_polished,
        "ai_status_note": ai_note,
        "summary": stats,
        "markdown_content": md_content,
        "html_content": html_content,
        "csv_content": csv_content,
    }
