"""Render the README with Core's real Markdown worker and verify its logos."""

import json
import os
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    root = Path(__file__).resolve().parents[1]
    frontend = Path(os.environ["HA_FRONTEND_PATH"])
    class Handler(SimpleHTTPRequestHandler):
        def translate_path(self, path):
            if path.startswith("/repo/"):
                return str(root / path.removeprefix("/repo/").split("?", 1)[0])
            return str(frontend / path.lstrip("/"))
        def log_message(self, *_args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"],
                executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
            for theme in ("light", "dark"):
                page = browser.new_page(color_scheme=theme)
                page.route("https://raw.githubusercontent.com/Wheemer/ha-xsense/main/**",
                    lambda route: route.fulfill(path=str(root / route.request.url.split("/main/", 1)[1])))
                page.goto(f"http://127.0.0.1:{server.server_port}/repo/README.md")
                html = page.evaluate("""async ({content, worker}) => {
                  const instance = new Worker(worker, {type:'module'});
                  try {
                    return await new Promise((resolve,reject) => {
                      instance.onerror = event => reject(Error(event.message));
                      instance.onmessage = event => resolve(event.data);
                      instance.postMessage({id:'readme',type:'APPLY',path:['renderMarkdown'],
                        argumentList:[content,{gfm:true},{allowRelativeUrls:true}].map(value=>({type:'RAW',value}))});
                    });
                  } finally {instance.terminate();}
                }""", {"content": root.joinpath("README.md").read_text(),
                        "worker": "/frontend_latest/" + next(frontend.joinpath("frontend_latest").glob("markdown-worker.*.js")).name})
                assert html["type"] == "RAW", html
                rendered = "".join(html["value"])
                page.set_content('<base href="/repo/">' + rendered)
                for name in ("Home Assistant", "X-Sense"):
                    logo = page.get_by_alt_text(name, exact=True)
                    assert logo.count() == 1
                    logo.wait_for(state="visible")
                    page.wait_for_function("name => {const e=[...document.images].find(e=>e.alt===name);return e.complete && e.naturalWidth>0}", arg=name)
                    source = logo.evaluate("element=>element.currentSrc")
                    assert ("dark" in source) == (theme == "dark"), source
                page.close()
            browser.close()
        manifest = json.loads(root.joinpath("custom_components/xsense/manifest.json").read_text())
        assert {"@Wheemer", "@Jarnsen", "@theosnel"} <= set(manifest["codeowners"])
        print("Core Markdown worker: one logo per brand, correct light/dark asset, all three authors present")
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
