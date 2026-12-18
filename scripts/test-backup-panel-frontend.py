"""Navigate the stock authenticated HA frontend to Backup in Chromium."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix="xsense-panel-frontend-") as directory:
        output = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(directory)
        output.mkdir(parents=True, exist_ok=True)
        with (output / "core.log").open("w") as log:
            core = subprocess.Popen(
                [os.environ.get("HA_TEST_PYTHON", sys.executable),
                 str(ROOT / "tests/backup_panel_frontend_core.py"), directory],
                cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")},
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True,
            )
            try:
                line = core.stdout.readline()
                assert line, (output / "core.log").read_text()
                settings = json.loads(line)
                version = json.loads((ROOT / "custom_components/xsense/manifest.json").read_text())["version"]
                tag = "xsense-backup-panel-" + version.replace(".", "-")
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(
                        headless=True, args=["--no-sandbox"],
                        executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"),
                    )
                    for width in (390, 1280):
                        for delayed in (False, True):
                            context = browser.new_context(
                                viewport={"width": width, "height": 900}, accept_downloads=True,
                            )
                            page = context.new_page()
                            page.on("dialog", lambda dialog: dialog.accept())
                            page.set_default_timeout(15000)
                            errors, metadata_requests = [], []
                            page.on("pageerror", lambda error: errors.append(str(error)))
                            def request_started(request):
                                url = urlsplit(request.url)
                                if request.method == "GET" and url.path == "/api/xsense/migration" and not url.query:
                                    metadata_requests.append(request.url)
                            page.on("request", request_started)
                            if delayed:
                                def delay_catalog(route):
                                    time.sleep(0.5)
                                    route.continue_()
                                page.route("**/xsense_migration_static/migration-localize.js*", delay_catalog)
                            tokens = {
                                "hassUrl": settings["url"], "clientId": settings["url"] + "/",
                                "access_token": settings["access_token"],
                                "refresh_token": settings["refresh_token"],
                                "token_type": "Bearer", "expires_in": 1800,
                                "expires": int(time.time() * 1000) + 1800000,
                            }
                            page.add_init_script(
                                "localStorage.setItem('hassTokens', " + json.dumps(json.dumps(tokens)) + ")"
                            )
                            page.goto(settings["url"] + "/xsense-backup")
                            for visit in range(3):
                                page.get_by_role("heading", name="X-Sense Backup", exact=True).wait_for()
                                page.get_by_text("panel-test@example.invalid", exact=True).wait_for()
                                if width == 390 and not delayed and visit == 0:
                                    # Confirm the isolated server's ephemeral loopback port.
                                    page.locator("dialog-http-pending-config").get_by_role(
                                        "button", name="Confirm", exact=True
                                    ).click()
                                state = page.locator(tag).evaluate("""element => ({
                                    ready: element.ready,
                                    ownHass: Object.hasOwn(element, 'hass'),
                                    receivedHass: !!element._hass,
                                    host: element.parentElement.localName
                                })""")
                                assert state == {"ready": True, "ownHass": False,
                                                 "receivedHass": True, "host": "ha-panel-custom"}, state
                                assert len(metadata_requests) == visit + 1, (width, delayed, visit, len(metadata_requests), page.url)
                                assert page.get_by_role("button", name="Choose backup", exact=True).is_enabled()
                                if visit == 0:
                                    with page.expect_download() as downloaded:
                                        page.get_by_role("button", name="Export backup", exact=True).click()
                                    target = output / f"export-{width}-{delayed}.json"
                                    downloaded.value.save_as(target)
                                    exported = json.loads(target.read_text())
                                    assert exported["format"] == "xsense-migration"
                                    entity = exported["entities"][0]
                                    updated = page.locator(tag).evaluate("""(element, entityId) =>
                                        element._hass.callWS({type:'config/entity_registry/update',
                                            entity_id:entityId, name:'Changed after export'})
                                    """, entity["entity_id"])
                                    assert updated["entity_entry"]["name"] == "Changed after export"
                                    page.locator("#file").set_input_files(str(target))
                                    page.get_by_role("button", name="Check import", exact=True).click()
                                    page.get_by_role("button", name="Restore backup", exact=True).wait_for()
                                    page.get_by_role("button", name="Restore backup", exact=True).click()
                                    page.get_by_role("status").filter(has_text="X-Sense restore complete").wait_for()
                                    restored = page.locator(tag).evaluate("""(element, entityId) =>
                                        element._hass.callWS({type:'config/entity_registry/get',entity_id:entityId})
                                    """, entity["entity_id"])
                                    assert restored["name"] == entity["name"]
                                    page.screenshot(path=str(output / f"backup-{width}-{delayed}.png"))
                                    if width == 390:
                                        page.locator(tag).locator("ha-menu-button").click()
                                    page.get_by_role("link", name="Overview", exact=True).click()
                                    page.locator(tag).wait_for(state="detached")
                                    page.go_back()
                                elif visit == 1:
                                    page.reload()
                            assert errors == [], errors
                            context.close()
                            print(f"Stock HA frontend: width={width}, delayed={delayed}, load/navigation/reload/export/restore passed")
                    browser.close()
            finally:
                if core.poll() is None:
                    core.stdin.write("stop\n")
                    core.stdin.flush()
                    core.communicate(timeout=45)
                assert core.returncode == 0, (output / "core.log").read_text()


if __name__ == "__main__":
    main()
