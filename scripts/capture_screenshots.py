"""Playwright script to start the live FastAPI server on port 8010 and capture 5 key demo screenshots."""

import subprocess
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "docs" / "screenshots"
BASE_URL = "http://127.0.0.1:8010"


def wait_for_server(timeout_s: float = 15.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            r = httpx.get(f"{BASE_URL}/api/health", timeout=1.5)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise RuntimeError("Server did not become ready on 127.0.0.1:8010 within timeout")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    server_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8010"],
        cwd=str(ROOT_DIR),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    console_errors = []
    failed_requests = []

    try:
        wait_for_server()
        with sync_playwright() as p:
            browser = None
            for ch in ("msedge", "chrome", None):
                try:
                    browser = p.chromium.launch(headless=True, channel=ch) if ch else p.chromium.launch(headless=True)
                    break
                except Exception:
                    continue
            if browser is None:
                raise RuntimeError("No Chromium/Edge/Chrome browser available for Playwright")

            # Desktop context (1440x900)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1.5)
            page = ctx.new_page()
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("requestfailed", lambda req: failed_requests.append(f"{req.url}: {req.failure}"))

            # 1. Full Dashboard Dark Command Wall
            page.goto(BASE_URL, wait_until="networkidle")
            page.wait_for_selector(".alert-item")
            page.wait_for_timeout(500)
            page.screenshot(path=str(OUT_DIR / "01_dashboard_dark.png"))
            print("[OK] Captured 01_dashboard_dark.png")

            # 2. Three-Way Linkage (Click CAM-JA-01 Bagong House on SVG map)
            page.locator('g.cam-pin-group[data-camera-id="CAM-JA-01"]').click(force=True)
            page.wait_for_timeout(600)
            page.screenshot(path=str(OUT_DIR / "02_three_way_linkage.png"))
            print("[OK] Captured 02_three_way_linkage.png")

            # Clear camera filter, select a resolved alert with full audit timeline (or perform review)
            page.locator("#btnClearCamera").click()
            page.wait_for_timeout(400)
            # Pick first pending alert and confirm it so judges see live review action + audit hash
            page.locator("#operatorIdInput").fill("ZB-01")
            page.locator("#disposalMeasureInput").fill("已通知一元所步巡民警到场核查并引导分流")
            page.locator("#reviewNoteInput").fill("值班员放大复核画面确认人流密度偏高，已启动现场疏导")
            page.locator("#btnActionConfirm").click()
            page.wait_for_timeout(650)
            # Scroll detail pane slightly so both buttons and audit timeline are clearly visible
            page.eval_on_selector("#detailContent", "el => el.scrollTop = 260")
            page.wait_for_timeout(300)
            page.screenshot(path=str(OUT_DIR / "03_review_audit_loop.png"))
            print("[OK] Captured 03_review_audit_loop.png")

            # 4. Automated Daily Report Modal (Generate & Archive)
            page.locator("#btnOpenReport").click()
            page.wait_for_timeout(500)
            page.locator("#btnGenerateReport").click()
            page.wait_for_timeout(700)
            page.screenshot(path=str(OUT_DIR / "04_daily_report.png"))
            print("[OK] Captured 04_daily_report.png")
            page.locator("#btnCloseReport").click()
            page.wait_for_timeout(300)

            # 5. Mobile Responsive + Light Theme (412x915)
            page.locator("#btnThemeToggle").click()
            page.wait_for_timeout(350)
            page.set_viewport_size({"width": 412, "height": 915})
            page.wait_for_timeout(400)
            # Show the map pane on mobile light theme first, or detail pane
            page.locator('.mobile-tab[data-target="detail"]').click()
            page.wait_for_timeout(450)
            page.eval_on_selector("#detailContent", "el => el.scrollTop = 0")
            page.wait_for_timeout(250)
            page.screenshot(path=str(OUT_DIR / "05_mobile_light_theme.png"))
            print("[OK] Captured 05_mobile_light_theme.png")

            browser.close()

        print(f"Console errors: {len(console_errors)}")
        print(f"Failed requests: {len(failed_requests)}")
        if console_errors:
            print("CONSOLE ERRORS:", console_errors)
        if failed_requests:
            print("FAILED REQUESTS:", failed_requests)
        assert len(console_errors) == 0, f"Console errors detected: {console_errors}"
        assert len(failed_requests) == 0, f"Failed requests detected: {failed_requests}"
        print("=== All 5 screenshots captured cleanly with 0 console/network errors ===")
    finally:
        server_proc.terminate()
        try:
            server_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server_proc.kill()


if __name__ == "__main__":
    main()
