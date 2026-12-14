"""Exercise backup/export UI in Chromium against isolated API fixtures."""

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    root = Path(__file__).resolve().parents[1]
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, args=["--no-sandbox"],
            executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"),
        )
        for exporter in (False, True):
            for width in (390, 1440):
                page = browser.new_page(viewport={"width": width, "height": 900}, accept_downloads=True)
                page.on("dialog", lambda dialog: dialog.accept())
                errors = []
                page.on("pageerror", lambda error, errors=errors: errors.append(str(error)))
                page.set_content("<body style='margin:0'></body>")
                page.add_script_tag(path=str(root / "custom_components/xsense/frontend/migration-panel.js"), type="module")
                page.evaluate("""async exporter => {
                  await customElements.whenDefined('xsense-migration-panel');
                  window.writes=[];
                  window.source={format:'xsense-migration',version:1,instance:'fixture',account:'fixture',settings:{},
                    devices:[{id:'old-device'}],entities:[{id:'old-entity',entity_id:'sensor.hall'}]};
                  window.config={triggers:[{device_id:'old-device'}]};
                  const panel=document.createElement('xsense-migration-panel');
                  panel.hass={states:{'automation.hall':{entity_id:'automation.hall',attributes:{id:'hall'}}},
                    callWS:async value=>value.type==='config/entity_registry/list'
                      ? [{entity_id:'automation.hall',unique_id:'hall'}] : window.writes.push(value),
                    callApi:async(method,url,data)=>{
                      if(url==='xsense/migration' && method==='GET')return {export_only:exporter,entries:[{id:'account',title:'My account'}]};
                      if(url.startsWith('xsense/migration?'))return structuredClone(window.source);
                      if(url.startsWith('config/automation/')){
                        if(method==='POST')window.config=structuredClone(data);
                        return structuredClone(window.config);
                      }
                      if(data?.action==='preview')return {operations:[{apply:{type:'apply'},undo:{type:'undo'}}],automations:[
                        {id:'hall',before:{triggers:[{device_id:'old-device'}]},after:{triggers:[{device_id:'new-device'}]}}
                      ]};
                      if(data?.action==='settings'){window.writes.push('settings');return {restored:true};}
                      throw Error('Unexpected API call '+url);
                    }};
                  document.body.append(panel);
                }""", exporter)
                title = "X-Sense Migration" if exporter else "X-Sense Backup"
                page.get_by_role("heading", name=title, exact=True).wait_for()
                with page.expect_download() as download:
                    page.get_by_role("button", name="Export", exact=True).click()
                export_path = output / f"export-{exporter}-{width}.json"
                download.value.save_as(export_path)
                document = json.loads(export_path.read_text())
                assert document["automations"][0]["id"] == "hall"
                assert page.locator("#import").is_visible() is (not exporter)
                if not exporter:
                    page.locator("#file").set_input_files(str(export_path))
                    page.get_by_role("button", name="Check import").click()
                    page.get_by_role("button", name="Restore", exact=True).click()
                    page.get_by_role("status").filter(has_text="Import completed").wait_for()
                    assert page.evaluate("window.config.triggers[0].device_id") == "new-device"
                    assert page.evaluate("window.writes.length") == 2
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path=str(output / f"backup-{exporter}-{width}.png"), full_page=True)
                assert not errors, errors
                page.close()
        browser.close()
    print("Chromium: export/import workflows and both panel variants passed at 390px and 1440px")


if __name__ == "__main__":
    main()
