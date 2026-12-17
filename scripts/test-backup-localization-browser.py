"""Render backup UI, confirmations and errors in every supported HA locale."""

import json
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "custom_components/xsense/frontend"


def main():
    import hass_frontend

    frontend = Path(os.environ.get("HA_FRONTEND_PATH", hass_frontend.where()))
    source = (ASSETS / "migration-localize.js").read_text()
    catalogs = json.loads(source[source.index("{"):source.rindex(";")])
    aliases = {"nb": "no", "zh-Hans": "zh-CN", "zh-Hant": "zh-TW",
               "de-DE": "de", "pt_BR": "pt-BR", "zh-Hant-HK": "zh-TW", "nb-NO": "no"}
    locales = sorted(path.stem for path in (ROOT / "custom_components/xsense/translations").glob("*.json"))
    locales += ["de-DE", "pt_BR", "zh-Hant-HK", "nb-NO"]
    version = json.loads((ROOT / "custom_components/xsense/manifest.json").read_text())["version"]
    tag = "xsense-backup-panel-" + version.replace(".", "-")
    sample = {"format": "xsense-migration", "version": 1, "devices": [], "entities": [], "automations": []}
    messages = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        for width in (390, 1100):
            page = browser.new_page(viewport={"width": width, "height": 900}, accept_downloads=True)
            page.set_default_timeout(15000)
            errors = []
            requests = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda request: requests.append(request.url))

            def route(request):
                path = urlparse(request.request.url).path.lstrip("/")
                if not path:
                    request.fulfill(body="<html><body style='margin:0'></body></html>", content_type="text/html")
                    return
                target = (ASSETS / path.removeprefix("xsense_migration_static/")
                          if path.startswith("xsense_migration_static/") else frontend / path)
                request.fulfill(path=str(target)) if target.is_file() else request.fulfill(status=404, body="Not found")

            page.route("http://xsense.test/**", route)
            page.goto("http://xsense.test/")
            page.evaluate("""async ({app, panel}) => {
              window.latestJS = true;
              await import(app); await customElements.whenDefined('ha-button');
              await import(panel);
            }""", {"app": "/frontend_latest/" + next((frontend / "frontend_latest").glob("app.*.js")).name,
                    "panel": f"/xsense_migration_static/migration-panel.js?v={version}"})
            page.on("dialog", lambda dialog: (messages.append(dialog.message), dialog.dismiss()))
            for locale in locales:
                canonical = aliases.get(locale, locale)
                catalog = catalogs[canonical]
                page.evaluate("""({locale,tag,sample}) => {
                  window.backupCalls = []; window.failPreview = false;
                  window.backupPanel = document.createElement(tag);
                  window.backupHass = {language:locale, locale:{language:'en'}, localize:key=>key,
                    callApi:async (method,path,data) => {
                      window.backupCalls.push(data?.action || method);
                      if (method === 'GET' && path === 'xsense/migration') return {
                        export_only:false, entries:[{id:'account',title:'Account',account_label:'person@example.com'}]};
                      if (method === 'GET') return structuredClone(sample);
                      if (window.failPreview) throw {body:{message:'This backup belongs to a different X-Sense account'}};
                      return {operations:[],automations:[],unprovided_entities:['alarm_control_panel.saved_name']};
                    }};
                  window.backupPanel.hass = window.backupHass;
                  document.body.append(window.backupPanel);
                }""", {"locale": locale, "tag": tag, "sample": sample})
                page.wait_for_function("window.backupPanel.ready")
                assert page.locator("h1").inner_text() == catalog["X-Sense Backup"], locale
                for selector, text in (("#export", "Export backup"), ("#choose", "Choose backup"),
                                       ("#preview", "Check import"), ("#apply", "Restore backup")):
                    assert page.locator(selector).inner_text() == catalog[text], (locale, selector)
                assert page.locator("#account-title").inner_text() == "person@example.com"
                assert page.evaluate("window.backupPanel.dir") == ("rtl" if canonical in {"ar", "fa", "he"} else "ltr")
                with page.expect_download():
                    page.locator("#export").click()
                assert catalog["Exported {devices} devices, {entities} entities and {automations} automations. Keep the file private. Scripts and dashboards with internal device IDs need manual review."].split("{devices}")[0] in page.locator("#status").inner_text()
                page.locator("#file").set_input_files({"name": "backup.json", "mimeType": "application/json", "buffer": json.dumps(sample).encode()})
                page.locator("#preview").click()
                page.wait_for_function("!window.backupPanel.busy")
                assert catalog["Not currently provided:"] in page.locator("#status").inner_text(), locale
                assert "alarm_control_panel.saved_name" in page.locator("#status").inner_text()
                messages.clear()
                page.locator("#apply").click()
                page.wait_for_function("!window.backupPanel.busy")
                assert len(messages) == 1 and messages[0].startswith(catalog["Restore X-Sense entity IDs, settings and automation references?"]), locale
                assert "alarm_control_panel.saved_name" in messages[0]
                assert "restore_plan" not in page.evaluate("window.backupCalls")
                page.evaluate("window.failPreview = true")
                page.locator("#preview").click()
                page.wait_for_function("!window.backupPanel.busy")
                assert page.get_by_role("alert").inner_text() == f'{catalog["Checking backup"]}: {catalog["This backup belongs to a different X-Sense account"]}', locale
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (locale, width)
                count = len(page.evaluate("window.backupCalls"))
                page.evaluate("window.backupPanel.hass = {...window.backupHass, language:'de-DE'}")
                assert page.locator("#apply").inner_text() == catalogs["de"]["Restore backup"]
                assert catalogs["de"]["This backup belongs to a different X-Sense account"] in page.get_by_role("alert").inner_text()
                assert page.evaluate("window.backupPanel.shadowRoot.querySelector('#file').files[0].name") == "backup.json"
                assert len(page.evaluate("window.backupCalls")) == count
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (locale, width)
                page.evaluate("window.backupPanel.remove()")
            assert not errors, errors
            for asset in ("migration-language.js", "migration-localize.js"):
                urls = [url for url in requests if asset in url]
                assert urls and all(f"?v={version}" in url for url in urls), (asset, urls)
            page.close()
        browser.close()
    print(f"Backup localization: {len(locales) * 2} desktop/mobile cases passed; HA language, aliases, RTL, export, confirmation, errors, live language changes and retained file selection")


if __name__ == "__main__":
    main()
