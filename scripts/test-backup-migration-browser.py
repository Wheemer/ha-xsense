"""Same-browser exporter/importer migration across actual isolated Core restarts."""

import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from stock_options_harness import OPEN_OPTIONS_DIALOG

ROOT = Path(__file__).resolve().parents[1]


class Core:
    def __init__(self, directory, phase):
        self.log = open(Path(directory) / f"core-{phase}.log", "w")
        self.process = subprocess.Popen(
            [os.environ.get("HA_TEST_PYTHON", sys.executable), str(ROOT / "tests/migration_browser_core.py"), directory, phase],
            cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log,
            text=True, bufsize=1,
        )
        self.lock = threading.Lock()
        line = self.process.stdout.readline()
        if not line:
            self.log.flush()
            raise AssertionError(Path(self.log.name).read_text())
        self.entry_id = json.loads(line)["entry_id"]

    def command(self, value):
        with self.lock:
            self.process.stdin.write(json.dumps(value) + "\n")
            self.process.stdin.flush()
            line = self.process.stdout.readline()
            if not line:
                raise AssertionError(Path(self.log.name).read_text())
            reply = json.loads(line)
            if "error" in reply:
                raise AssertionError(reply["error"])
            return reply["result"]

    def stop(self):
        if self.process.poll() is None:
            self.process.stdin.write('{"operation":"stop"}\n')
            self.process.stdin.flush()
            self.process.communicate(timeout=45)
        self.log.close()
        assert self.process.returncode == 0, Path(self.log.name).read_text()


def check(browser, frontend, width, warm_cache):
    version = json.loads((ROOT / "custom_components/xsense/manifest.json").read_text())["version"]
    tag = "xsense-backup-panel-" + version.replace(".", "-")
    app = next((frontend / "frontend_latest").glob("app.*.js"))
    translations = json.loads((ROOT / "custom_components/xsense/translations/en.json").read_text())
    fixture = {"rpc": True, "noAutoOpen": True, "language": "en", "translations": translations}
    with tempfile.TemporaryDirectory(prefix="xsense-browser-core-") as directory:
        backend = [Core(directory, "upstream")]
        page = browser.new_page(viewport={"width": width, "height": 900}, accept_downloads=True)
        page.set_default_timeout(15000)
        errors = []
        confirmations = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        def confirm_restore(dialog):
            confirmations.append(dialog.message)
            dialog.accept()
        page.on("dialog", confirm_restore)
        page.expose_function("coreCommand", lambda command: backend[0].command(command))

        def route(request):
            path = urlparse(request.request.url).path.lstrip("/")
            if not path:
                request.fulfill(body="<html><body></body></html>", content_type="text/html")
                return
            target = (ROOT / "custom_components/xsense/frontend" / path.removeprefix("xsense_migration_static/")
                      if path.startswith("xsense_migration_static/") else frontend / path)
            if target == app:
                source = target.read_text()
                hook = "var n=r(89018);"
                assert source.count(hook) == 1
                request.fulfill(body=source.replace(hook, "window.testFrontendRequire=r;" + hook), content_type="text/javascript")
            elif target.is_file():
                request.fulfill(path=str(target))
            else:
                request.fulfill(status=404, body="Not found")

        page.route("http://xsense.test/**", route)

        def initialize():
            page.evaluate("async url=>{await import(url)}", "/frontend_latest/" + app.name)
            page.evaluate(OPEN_OPTIONS_DIALOG, fixture)

        def mount_backup():
            registration = backend[0].command({"operation": "panel"})
            assert registration["name"] == tag
            assert "?v=" in registration["module_url"]
            page.evaluate("""async ({url,tag})=>{
              document.querySelector('dialog-data-entry-flow')?.remove();
              document.querySelector('[data-test-panel]')?.remove();
              await import(url);
              const panel=document.createElement(tag);
              panel.dataset.testPanel='true';panel.hass=window.fixtureHass;
              document.body.append(panel);
            }""", {"url": registration["module_url"], "tag": registration["name"]})
            page.get_by_role("heading", name="X-Sense Backup", exact=True).wait_for(timeout=15000)
            page.get_by_role("button", name="Choose backup", exact=True).wait_for()
            assert page.locator("#import").is_visible()

        try:
            page.goto("http://xsense.test/")
            initialize()
            if warm_cache:
                page.evaluate("async()=>{await window.fixtureHass.loadBackendTranslation('options','xsense')}")
                assert page.evaluate("window.optionRequestCount()") == 1
            page.add_script_tag(path=str(ROOT / "tests/fixtures/upstream-migration-panel.js"), type="module")
            page.evaluate("""()=>{
              const panel=document.createElement('xsense-migration-panel');
              panel.dataset.testPanel='true';panel.hass=window.fixtureHass;document.body.append(panel);
            }""")
            page.get_by_role("heading", name="X-Sense Migration", exact=True).wait_for()
            with page.expect_download() as download:
                page.get_by_role("button", name="Export backup", exact=True).click()
            exported = Path(directory) / "xsense-backup.json"
            download.value.save_as(exported)
            source = json.loads(exported.read_text())
            assert source["automations"] and source["entities"] and source["devices"]
            backend[0].command({"operation": "uninstall"})
            old_pid = backend[0].process.pid
            backend[0].stop()
            backend[0] = Core(directory, "destination")
            assert backend[0].process.pid != old_pid
            page.evaluate("()=>window.coreReconnected()")
            # Without refreshing this page, the upstream constructor is still
            # registered. The destination must nevertheless expose Import.
            assert page.evaluate("!!customElements.get('xsense-migration-panel')")
            mount_backup()
            page.evaluate("document.querySelector('[data-test-panel]').remove()")
            page.evaluate("entry=>window.openOptions(entry)", backend[0].entry_id)
            if warm_cache:
                page.get_by_text("Recordings", exact=True).wait_for()
                page.get_by_text("Set up SBS50 broker", exact=True).wait_for()
                assert page.get_by_text("Backup", exact=True).count() == 0
                assert page.evaluate("window.optionRequestCount()") == 1
                # Documented #102 recovery: reload the same tab, not a new
                # browser/context or another Core restart.
                page.reload()
                initialize()
                page.evaluate("entry=>window.openOptions(entry)", backend[0].entry_id)
            page.get_by_text("Backup", exact=True).click()
            page.get_by_text("Show backup panel", exact=True).wait_for()
            mount_backup()
            page.locator("#file").set_input_files(str(exported))
            page.get_by_role("button", name="Check import", exact=True).click()
            obsolete_panel = os.environ.get("XSENSE_TEST_OBSOLETE_PANEL") == "1"
            page.get_by_role("status").filter(has_text="Not currently provided" if obsolete_panel else "legacy SBS50 alarm entry").wait_for(timeout=15000)
            page.get_by_role("button", name="Restore backup", exact=True).click()
            page.get_by_role("status").filter(has_text="X-Sense restore complete").wait_for(timeout=15000)
            if obsolete_panel:
                assert len(confirmations) == 1
                assert "alarm_control_panel.basisstation_alarm" in confirmations[0]
                assert "remain unavailable" in confirmations[0]
            before_restart = backend[0].command({"operation": "verify"})
            backend[0].stop()
            backend[0] = Core(directory, "verify")
            assert backend[0].command({"operation": "verify"}) == before_restart
            page.evaluate("()=>window.coreReconnected()")
            mount_backup()
            assert not errors, errors
            print(f"Same browser {width}px warm_cache={warm_cache}: real export, Core restart, Backup, Import, saved references, second Core restart passed", flush=True)
        finally:
            page.close()
            backend[0].stop()


def main():
    if path := os.environ.get("HA_FRONTEND_PATH"):
        frontend = Path(path)
    else:
        import hass_frontend
        frontend = hass_frontend.where()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        for width in (390, 1100):
            for warm_cache in (False, True):
                check(browser, frontend, width, warm_cache)
        previous = os.environ.get("XSENSE_TEST_OBSOLETE_PANEL")
        try:
            os.environ["XSENSE_TEST_OBSOLETE_PANEL"] = "1"
            for width in (390, 1100):
                check(browser, frontend, width, False)
        finally:
            if previous is None:
                os.environ.pop("XSENSE_TEST_OBSOLETE_PANEL", None)
            else:
                os.environ["XSENSE_TEST_OBSOLETE_PANEL"] = previous
        browser.close()


if __name__ == "__main__":
    main()
