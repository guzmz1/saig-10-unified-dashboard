"""End-to-end automated acceptance tests for #10 Unified Alert Dashboard & Human Review Loop."""

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

from backend.config import ALERT_SOURCES, SCREENSHOT_DIR
from backend.database import today_str
from backend.main import app


def run_e2e() -> None:
    print("=== Starting #10 Unified Alert Dashboard E2E Acceptance Suite ===")
    with TestClient(app) as client:
        # 1. Health & Compliance Red-line Checks
        r = client.get("/api/health")
        assert r.status_code == 200, f"Health failed: {r.text}"
        health = r.json()
        assert health["offline_mode"] is True
        assert health["face_recognition"] is False
        assert health["auto_disposition"] is False
        print("[PASS] 1. Health check & red-line compliance flags verified")

        # 2. Bootstrap & Seed Verification (>= 30 alerts, 10 cameras, #08 default OFF)
        r = client.get("/api/bootstrap")
        assert r.status_code == 200
        boot = r.json()
        assert len(boot["cameras"]) == 10, f"Expected 10 cameras, got {len(boot['cameras'])}"
        assert len(boot["sources"]) == 9, f"Expected 9 sources (#01-#09), got {len(boot['sources'])}"
        assert boot["settings"]["module_08_enabled"] is False, "#08 module must default to OFF"
        assert boot["settings"]["ai_polish_enabled"] is False, "AI polish must default to OFF"

        all_alerts_resp = client.get("/api/alerts?include_module_08=true&limit=500")
        assert all_alerts_resp.status_code == 200
        all_alerts = all_alerts_resp.json()["items"]
        assert len(all_alerts) >= 30, f"Expected >=30 seeded alerts, got {len(all_alerts)}"
        seeded_sources = {a["source_code"] for a in all_alerts}
        assert seeded_sources == set(ALERT_SOURCES.keys()), f"Missing seeded sources: {set(ALERT_SOURCES.keys()) - seeded_sources}"
        print(f"[PASS] 2. Seed data verified: {len(boot['cameras'])} cameras, {len(all_alerts)} alerts covering #01-#09")

        # 3. Red-line Guardrail: Reject non-127.0.0.1 AI endpoint
        bad_ai = client.patch("/api/settings", json={"ai_local_endpoint": "https://api.openai.com/v1/chat/completions"})
        assert bad_ai.status_code == 400, f"Expected 400 for external AI host, got {bad_ai.status_code}"
        print("[PASS] 3. Cloud AI endpoint strictly blocked by code-level 127.0.0.1 guardrail")

        # 4. Ingest all #01-#09 sources via POST /api/alerts/ingest
        ingested_ids = []
        for idx, code in enumerate(sorted(ALERT_SOURCES.keys()), start=1):
            cam_id = f"CAM-JA-{idx:02d}"
            payload = {
                "source_code": code,
                "camera_id": cam_id,
                "title": f"E2E 联调测试提示 #{code}",
                "summary": f"自动验收测试注入 #{code} 提示（零人脸/零身份信息，仅作人工复核）",
                "severity": "high" if code in ("01", "03", "04", "06") else "medium",
                "confidence": 0.86,
            }
            resp = client.post("/api/alerts/ingest", json=payload)
            assert resp.status_code == 201, f"Ingest #{code} failed: {resp.text}"
            created = resp.json()
            assert created["status"] == "pending", "Ingested alert must start as pending (no auto-disposition)"
            assert created["source_code"] == code
            assert created["camera_id"] == cam_id
            # Verify generated PNG screenshot exists on disk and is served
            img_file = SCREENSHOT_DIR / Path(created["screenshot_path"]).name
            assert img_file.exists() and img_file.stat().st_size > 1000, f"Missing screenshot: {img_file}"
            img_http = client.get(created["screenshot_path"])
            assert img_http.status_code == 200 and img_http.headers["content-type"].startswith("image/")
            ingested_ids.append(created["alert_id"])
        print(f"[PASS] 4. All #01-#09 ingest API tests passed ({len(ingested_ids)} new alerts + auto PNG frames)")

        # 5. Three-Way Linkage Consistency Check (Map Camera <-> Alert List <-> Detail & Screenshot)
        cams = client.get("/api/cameras?include_module_08=true").json()
        cam01 = next(c for c in cams if c["camera_id"] == "CAM-JA-01")
        cam01_alerts = client.get("/api/alerts?camera_id=CAM-JA-01&include_module_08=true").json()["items"]
        assert len(cam01_alerts) == cam01["counts"]["total"], (
            f"Map count ({cam01['counts']['total']}) != List count ({len(cam01_alerts)}) for CAM-JA-01"
        )
        detail01 = client.get(f"/api/alerts/{cam01_alerts[0]['alert_id']}").json()
        assert detail01["camera_id"] == "CAM-JA-01"
        assert detail01["map_x"] == cam01["map_x"] and detail01["map_y"] == cam01["map_y"]
        assert detail01["screenshot_path"].startswith("/screenshots/")
        print(f"[PASS] 5. Three-way linkage verified (CAM-JA-01 count={cam01['counts']['total']}, coords=({detail01['map_x']},{detail01['map_y']}))")

        # 6. Human Review Loop & Immutable Audit Trail (Confirm -> Resolved, and False Positive)
        target_resolve = ingested_ids[0]  # #01
        target_fp = ingested_ids[5]       # #06

        r_conf = client.post(
            f"/api/alerts/{target_resolve}/review",
            json={
                "action": "confirmed",
                "operator_id": "ZB-E2E",
                "note": "值班员复核确认广场客流密度偏高",
                "disposal_measure": "已通知步巡民警到场疏导",
            },
        )
        assert r_conf.status_code == 200
        assert r_conf.json()["alert"]["status"] == "confirmed"

        r_res = client.post(
            f"/api/alerts/{target_resolve}/review",
            json={
                "action": "resolved",
                "operator_id": "ZB-E2E",
                "note": "现场疏导完毕，密度回落正常",
                "disposal_measure": "已完成闭环",
            },
        )
        assert r_res.status_code == 200
        res_alert = r_res.json()["alert"]
        assert res_alert["status"] == "resolved"
        assert len(res_alert["review_actions"]) == 2
        assert res_alert["review_actions"][0]["from_status"] == "pending"
        assert res_alert["review_actions"][0]["to_status"] == "confirmed"
        assert res_alert["review_actions"][1]["from_status"] == "confirmed"
        assert res_alert["review_actions"][1]["to_status"] == "resolved"
        assert len(res_alert["review_actions"][0]["audit_hash"]) == 16
        assert res_alert["review_actions"][0]["audit_hash"] != res_alert["review_actions"][1]["audit_hash"]

        r_fp = client.post(
            f"/api/alerts/{target_fp}/review",
            json={
                "action": "false_positive",
                "operator_id": "ZB-E2E",
                "note": "复核为普通雨伞反光，标记误报",
                "disposal_measure": "误报归档",
            },
        )
        assert r_fp.status_code == 200
        assert r_fp.json()["alert"]["status"] == "false_positive"
        print("[PASS] 6. Human review transitions (Confirm -> Resolved, False Positive) & chained SHA audit logs verified")

        # 7. Automated Daily Report Generation, Math Reconciliation, AI Graceful Fallback, and Exports
        t_date = today_str()
        rep_resp = client.post(
            "/api/reports/generate",
            json={
                "report_date": t_date,
                "operator_id": "ZB-E2E",
                "use_ai_polish": True,  # Tests graceful local-only fallback when Ollama is not running
                "include_disabled_modules": True,
            },
        )
        assert rep_resp.status_code == 201, f"Report generation failed: {rep_resp.text}"
        rep = rep_resp.json()
        summary = rep["summary"]

        # Math reconciliation checks
        sum_statuses = (
            summary["pending_count"]
            + summary["confirmed_count"]
            + summary["false_positive_count"]
            + summary["resolved_count"]
        )
        assert sum_statuses == summary["total_alerts"], (
            f"Status sum mismatch: {sum_statuses} != {summary['total_alerts']}"
        )
        sum_by_source = sum(s["total"] for s in summary["by_source"])
        assert sum_by_source == summary["total_alerts"], (
            f"Source sum mismatch: {sum_by_source} != {summary['total_alerts']}"
        )
        assert len(summary["details"]) == summary["total_alerts"]

        # Export endpoints (MD / CSV / HTML)
        rid = rep["report_id"]
        for fmt in ("md", "csv", "html"):
            exp = client.get(f"/api/reports/{rid}/export?fmt={fmt}")
            assert exp.status_code == 200, f"Export {fmt} failed"
            assert len(exp.content) > 200, f"Export {fmt} unexpectedly short"

        print(
            f"[PASS] 7. Daily report #{rid} ({t_date}) reconciled: total={summary['total_alerts']}, "
            f"reviewed={summary['reviewed_count']} ({summary['review_rate_pct']}%), "
            f"false_pos={summary['false_positive_count']} ({summary['false_positive_rate_pct']}%), "
            f"resolved={summary['resolved_count']} ({summary['resolved_rate_pct']}%)"
        )

        # Clean up our E2E injected test alerts so DB stays crisp & clean for demo
        from backend.database import get_conn

        with get_conn() as conn:
            for aid in ingested_ids:
                conn.execute("DELETE FROM review_actions WHERE alert_id = ?", (aid,))
                conn.execute("DELETE FROM alerts WHERE alert_id = ?", (aid,))
            conn.execute("DELETE FROM daily_reports WHERE report_id = ?", (rid,))
        for aid in ingested_ids:
            fp = SCREENSHOT_DIR / f"{aid}.png"
            if fp.exists():
                fp.unlink()
        print("[PASS] 8. E2E test artifacts cleaned up cleanly")

    print("=== ALL E2E ACCEPTANCE CHECKS PASSED (8/8) ===")


if __name__ == "__main__":
    run_e2e()
