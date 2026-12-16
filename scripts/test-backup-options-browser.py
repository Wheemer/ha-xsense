"""Render Core's shipped options dialog, not a replacement menu component."""

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from stock_options_harness import OPEN_OPTIONS_DIALOG


def main():
    root = Path(__file__).resolve().parents[1]
    if "HA_FRONTEND_PATH" in os.environ:
        frontend = Path(os.environ["HA_FRONTEND_PATH"])
    else:
        import hass_frontend
        frontend = hass_frontend.where()
    python = os.environ.get("HA_TEST_PYTHON", sys.executable)
    package = Path(os.environ.get("XSENSE_PACKAGE_ROOT", root))
    result = subprocess.run(
        [python, str(root / "tests/backup_options_real_core_check.py")],
        cwd=package, env={**os.environ, "PYTHONPATH": str(package)},
        capture_output=True, text=True, check=True,
    )
    payload = json.loads(next(line.split("=", 1)[1] for line in result.stdout.splitlines()
                              if line.startswith("CORE_OPTIONS_JSON=")))
    language = os.environ.get("UI_LANGUAGE", "en")
    translations = json.loads((package / f"custom_components/xsense/translations/{language}.json").read_text())
    labels = translations["options"]["step"]["init"]["menu_options"]
    app = next((frontend / "frontend_latest").glob("app.*.js"))
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": int(os.environ.get("UI_WIDTH", "1100")), "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(error.stack))

        def route(request):
            path = urlparse(request.request.url).path.lstrip("/")
            if not path:
                request.fulfill(body="<html><body></body></html>", content_type="text/html")
                return
            target = frontend / path
            if target == app:
                code = target.read_text()
                hook = "var n=r(89018);"
                assert code.count(hook) == 1
                code = code.replace("var n=o[e]={exports:{}};return a[e].call", "if(!a[e])throw Error('Missing frontend module '+e);var n=o[e]={exports:{}};return a[e].call")
                request.fulfill(body=code.replace(hook, "window.testFrontendRequire=r;" + hook),
                                content_type="text/javascript")
            elif target.is_file():
                request.fulfill(path=str(target))
            else:
                print("Missing frontend asset:", path, flush=True)
                request.fulfill(status=404, body="Not found")

        page.route("http://xsense.test/**", route)
        page.goto("http://xsense.test/")
        page.evaluate("async path => {await import(path)}", "/frontend_latest/" + app.name)
        open_dialog = OPEN_OPTIONS_DIALOG
        fixture = {"payload": payload, "translations": translations, "language": language,
                   "stale": True}
        print(page.evaluate(open_dialog, fixture))
        try:
            page.get_by_text(labels["recordings"], exact=True).wait_for(timeout=15000)
            page.get_by_text(labels["local_mqtt"], exact=True).wait_for(timeout=15000)
            assert page.get_by_text(labels["backup"], exact=True).count() == 0
            assert page.evaluate("window.optionRequestCount()") == 1
            print("Reproduced: Core reconnect leaves cached options with no Backup label", flush=True)
            if output := os.environ.get("OPTIONS_SCREENSHOTS"):
                Path(output).mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(Path(output) / f"before-{language}-{page.viewport_size['width']}.png"))
            page.reload()
            page.evaluate("async path => {await import(path)}", "/frontend_latest/" + app.name)
            fixture["stale"] = False
            print(page.evaluate(open_dialog, fixture))
            page.get_by_text(labels["backup"], exact=True).wait_for(timeout=15000)
        except Exception:
            print("Browser errors:", errors, flush=True)
            print(page.evaluate("""() => {
              const text=node=>[node.textContent||'',...Array.from(node.querySelectorAll('*')).filter(e=>e.shadowRoot).map(e=>text(e.shadowRoot))].join('\\n');
              return {dialogError:window.dialogError,body:text(document.body)};
            }"""), flush=True)
            raise
        print("Backup visible in stock dialog")
        if output := os.environ.get("OPTIONS_SCREENSHOTS"):
            page.screenshot(path=str(Path(output) / f"after-{language}-{page.viewport_size['width']}.png"))
        page.get_by_text(labels["backup"], exact=True).click()
        checkbox_label = translations["options"]["step"]["backup"]["data"]["backup_panel_enabled"]
        page.get_by_text(checkbox_label, exact=True).wait_for(timeout=15000)
        print("Backup checkbox visible")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    main()
