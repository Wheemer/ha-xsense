"""Exercise backup/export UI in Chromium against isolated API fixtures."""

import json
import os
import sys
from itertools import product
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    root = Path(__file__).resolve().parents[1]
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    frontend = Path(os.environ["HA_FRONTEND_PATH"])
    version = json.loads((root / "custom_components/xsense/manifest.json").read_text())["version"]
    element_name = "xsense-backup-panel-" + version.replace(".", "-")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, args=["--no-sandbox"],
            executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"),
        )
        for exporter in (False, True):
            for width, dark, multiple in product((390, 1440), (False, True), (False, True)):
                page = browser.new_page(viewport={"width": width, "height": 900}, accept_downloads=True)
                page.on("dialog", lambda dialog: dialog.accept())
                errors = []
                page.on("pageerror", lambda error, errors=errors: errors.append(str(error)))
                page.on("console", lambda message: print(message.type, message.text) if message.type == "error" else None)
                def route(request):
                    from urllib.parse import urlparse
                    path = urlparse(request.request.url).path.lstrip("/")
                    if not path:
                        request.fulfill(body="<html><body style='margin:0;--primary-text-color:#212121;--secondary-text-color:#606060;--primary-background-color:#fafafa;--divider-color:#ddd;--primary-color:#03a9f4;--error-color:#db4437'></body></html>", content_type="text/html")
                    else:
                        target = (root / "custom_components/xsense/frontend" / path.removeprefix("xsense_migration_static/")
                                  if path.startswith("xsense_migration_static/")
                                  else frontend / path)
                        if target.is_file():
                            request.fulfill(path=str(target))
                        else:
                            print("Missing frontend asset:", path)
                            request.fulfill(status=404, body="Not found")
                page.route("http://xsense.test/**", route)
                page.goto("http://xsense.test/")
                page.evaluate("""dark => {
                  document.body.style.colorScheme = dark ? 'dark' : 'light';
                  if(dark) for(const [key,value] of Object.entries({
                    '--primary-text-color':'#e1e1e1','--secondary-text-color':'#aaa',
                    '--primary-background-color':'#111','--divider-color':'#444'}))
                    document.body.style.setProperty(key,value);
                  window.multipleAccounts = false;
                }""", dark)
                page.evaluate("value => window.multipleAccounts = value", multiple)
                page.evaluate("""async paths => {
                  window.latestJS = true;
                  for (const path of paths) await import(path);
                  if(paths.length) await customElements.whenDefined('ha-button');
                }""", ["/frontend_latest/" + next((frontend / "frontend_latest").glob(pattern)).name
                       for pattern in (() if os.environ.get("TEST_NATIVE_FALLBACK") else ("app.*.js",))])
                page.add_script_tag(path=str(root / "tests/fixtures/upstream-migration-panel.js"), type="module")
                page.evaluate("async url => {await import(url)}", f"/xsense_migration_static/migration-panel.js?v={version}")
                page.evaluate("""async ({exporter,tag}) => {
                  await customElements.whenDefined(tag);
                  window.writes=[];
                  window.source={format:'xsense-migration',version:1,instance:'fixture',account:'fixture',settings:{},
                    devices:[{id:'old-device'}],entities:[{id:'old-entity',entity_id:'sensor.hall'}],
                    automations:[{id:'hall',config:{triggers:[{device_id:'old-device'}]}}]};
                  window.config={triggers:[{device_id:'old-device'}]};
                  const panel=document.createElement(tag);
                  panel.hass=window.testHass={localize:key=>key, language:'en', locale:{language:'en'},
                    states:{'automation.hall':{entity_id:'automation.hall',attributes:{id:'hall'}}},
                    callWS:async value=>value.type==='config/entity_registry/list'
                      ? [{entity_id:'automation.hall',unique_id:'hall'}] : window.writes.push(value),
                    callApi:async(method,url,data)=>{
                      if(url==='xsense/migration' && method==='GET')return {export_only:exporter,entries:[{id:'account',title:'X-Sense Account',account_label:'person@example.com'},...(window.multipleAccounts?[{id:'second',title:'Second account',account_label:'second@example.com'}]:[])]};
                      if(url.startsWith('xsense/migration?')){
                        if(window.exportError)throw {body:{message:'Configuration unavailable'}};
                        if(window.holdExport)await new Promise(resolve=>window.releaseExport=resolve);
                        return structuredClone(window.source);
                      }
                      if(url.startsWith('config/automation/')){
                        if(method==='POST')window.config=structuredClone(data);
                        return structuredClone(window.config);
                      }
                      if(data?.action==='preview' || data?.action==='restore_plan')return {
                        legacy_alarm_entities:window.legacy && data.action==='preview'?['alarm_control_panel.base']:[],
                        created_entities:window.legacy && data.action==='restore_plan'?['alarm_control_panel.base']:[],
                        operations:[{apply:{type:'apply'},undo:{type:'undo'}}],automations:[
                        {id:'hall',before:{triggers:[{device_id:'old-device'}]},after:{triggers:[{device_id:'new-device'}]}}
                      ]};
                      if(data?.action==='settings'){window.writes.push('settings');return {restored:true};}
                      throw Error('Unexpected API call '+url);
                    }};
                  document.body.append(panel);
                }""", {"exporter": exporter, "tag": element_name})
                title = "X-Sense Migration" if exporter else "X-Sense Backup"
                page.get_by_role("heading", name=title, exact=True).wait_for()
                page.wait_for_function("tag => document.querySelector(tag).ready || document.querySelector(tag).shadowRoot.querySelector('[role=alert]')", arg=element_name)
                assert page.evaluate("tag => document.querySelector(tag).ready", element_name), page.locator("#status").inner_text()
                if not exporter:
                    # The actual upstream script reproduces #103 when it sees
                    # destination metadata. Its constructor remains registered
                    # even after its page is removed, as during a Core restart.
                    page.evaluate("""() => {
                      const old=document.createElement('xsense-migration-panel');
                      old.id='legacy-exporter';old.hass=window.testHass;
                      document.body.append(old);
                    }""")
                    page.get_by_text("This version does not provide migration export.", exact=True).wait_for()
                    page.evaluate("document.getElementById('legacy-exporter').remove()")
                if multiple:
                    page.get_by_label("X-Sense account").select_option("second")
                    assert page.evaluate("tag => document.querySelector(tag).entry", element_name) == "second"
                else:
                    assert not page.get_by_label("X-Sense account").is_visible()
                    assert page.locator("#account-title").inner_text() == "person@example.com"
                page.get_by_role("heading", name="X-Sense account", exact=True).wait_for()
                page.evaluate("window.exportError=true")
                page.get_by_role("button", name="Export backup", exact=True).click()
                page.get_by_role("alert").filter(has_text="Configuration unavailable").wait_for()
                assert "[object Object]" not in page.locator("#status").inner_text()
                page.evaluate("window.exportError=false; window.holdExport=true")
                with page.expect_download() as download:
                    page.get_by_role("button", name="Export backup", exact=True).click()
                    page.wait_for_function("!!window.releaseExport")
                    assert page.locator("#export").evaluate("element=>element.disabled && element.loading")
                    page.evaluate("window.releaseExport()")
                export_path = output / f"export-{exporter}-{width}-{dark}-{multiple}.json"
                download.value.save_as(export_path)
                document = json.loads(export_path.read_text())
                assert document["automations"][0]["id"] == "hall"
                assert page.locator("#import").is_visible() is (not exporter)
                if not exporter:
                    page.locator("#file").set_input_files(str(export_path))
                    page.get_by_role("button", name="Check import").click()
                    page.get_by_role("button", name="Restore backup", exact=True).click()
                    page.get_by_role("status").filter(has_text="X-Sense restore complete").wait_for()
                    assert page.evaluate("window.config.triggers[0].device_id") == "new-device"
                    assert page.evaluate("window.writes.length") == 2
                    page.evaluate("window.legacy=true; window.writes=[]; window.config={triggers:[{device_id:'old-device'}]}")
                    page.get_by_role("button", name="Check import").click()
                    page.get_by_role("status").filter(has_text="legacy SBS50 alarm entry").wait_for()
                    assert page.evaluate("window.writes.length") == 0
                    page.get_by_role("button", name="Restore backup", exact=True).click()
                    page.get_by_role("status").filter(has_text="X-Sense restore complete").wait_for()
                    assert page.evaluate("window.config.triggers[0].device_id") == "new-device"
                    assert page.evaluate("window.writes.length") == 2
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path=str(output / f"backup-{exporter}-{width}-{dark}-{multiple}.png"), full_page=True)
                if not exporter and width == 1440 and not dark and not multiple:
                    next_version = version + "-next"
                    next_element = "xsense-backup-panel-" + next_version.replace(".", "-")
                    page.evaluate("""async ({url,previous,next}) => {
                      await import(url);
                      if(customElements.get(previous)===customElements.get(next))throw Error('Reused previous panel constructor');
                      const panel=document.createElement(next);panel.hass=window.testHass;
                      document.querySelector(previous).replaceWith(panel);
                    }""", {"url": f"/xsense_migration_static/migration-panel.js?v={next_version}",
                           "previous": element_name, "next": next_element})
                    page.wait_for_function("tag=>document.querySelector(tag).ready", arg=next_element)
                    assert page.locator("#import").is_visible()
                assert not errors, errors
                page.close()
        browser.close()
    print("Chromium: both panel variants passed export/import, error/retry and loading checks at 390/1440px, light/dark, one/two accounts")


if __name__ == "__main__":
    main()
