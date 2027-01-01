"""Browser acceptance tests. Only the local simulated backend is used."""

import os
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "plugins/shangzi-sessions")
)
from app import Controller, create_server
from playwright.sync_api import expect, sync_playwright
from sample import Sample


def test():
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        c = Controller(Sample(), Path(folder))
        c.e.sync()
        c.e.n.seed(c.e)
        srv = create_server(c)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        b = pw.chromium.launch(channel="msedge", headless=True)
        p = b.new_page(viewport={"width": 1260, "height": 830}, accept_downloads=True)
        errors = []
        p.on("pageerror", lambda ex: errors.append(str(ex)))
        p.set_default_timeout(5500)
        p.goto(c.url)

        def click(a):
            p.locator('[data-a="' + a + '"]:visible').last.click()

        def wait():
            expect(p.locator("#dialog")).not_to_be_visible()

        def snap(n):
            p.wait_for_timeout(180)
            p.screenshot(path=str(Path(os.getenv("SZ_SHOTS", folder)) / (n + ".png")))
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")

        try:
            expect(p.locator("#count")).to_have_text("11")
            snap("panel")
            p.locator("#q").fill("夜景方案")
            expect(p.locator("#count")).to_have_text("1")
            expect(p.locator(".archived")).to_have_count(1)
            p.locator("#q").fill("")
            expect(p.locator("#count")).to_have_text("11")
            click("adopt")
            expect(p.locator("[data-edit]")).to_have_count(3)
            p.locator("[data-edit]").first.fill("📁 文件｜项目资料分期归档")
            p.locator("[data-keep]").last.uncheck()
            snap("review")
            import app

            urls = []
            app.launch = urls.append
            click("window")
            p.wait_for_timeout(300)
            peer = b.new_page(viewport={"width": 1100, "height": 710})
            peer.goto(urls.pop())
            expect(peer.locator("[data-edit]").first).to_have_value("📁 文件｜项目资料分期归档")
            expect(peer.locator("[data-keep]").last).not_to_be_checked()
            peer.locator("[data-a=commit]").click()
            expect(peer.locator("dialog")).not_to_be_visible()
            peer.close()
            p.reload()
            expect(p.locator("#count")).to_have_text("11")
            assert c.e.rows["sample-09"]["locked"] and c.e.rows["sample-11"]["locked"]
            p.locator("#q").fill("屋顶颜色")
            expect(p.locator("#count")).to_have_text("1")
            click("preview")
            expect(p.locator(".bubble")).to_have_count(2)
            click("name")
            p.locator("#val").fill("验收改名")
            click("submit")
            wait()
            assert c.e.n.get("sample-00")["name"] == "验收改名"
            click("logs")
            p.locator("[data-a=undo]").first.click()
            click("commit")
            wait()
            assert c.e.n.get("sample-00")["name"] != "验收改名"
            p.keyboard.press("F2")
            p.locator("#inlineName").fill("🎨 生图｜青岚体育场｜屋顶定稿")
            p.locator("#inlineName").press("Enter")
            expect(p.locator(".info b").first).to_have_text("生图｜青岚体育场｜屋顶定稿")
            expect(p.locator(".emoji").first).to_have_text("🎨")
            p.locator("#q").fill("")
            expect(p.locator("#count")).to_have_text("11")
            p.locator("[data-id]").first.check()
            p.locator("[data-id]").nth(1).check()
            click("section")
            p.select_option("#val", "report")
            click("submit")
            click("commit")
            wait()
            assert all(
                c.e.n.get("sample-0" + str(i))["section"] == "report" for i in range(2)
            )
            click("stats")
            expect(p.locator(".metric")).to_have_count(3)
            click("close")
            click("settings")
            expect(p.locator(".cat")).to_have_count(12)
            click("save")
            wait()
            p.set_viewport_size({"width": 390, "height": 805})
            p.wait_for_timeout(3900)
            snap("compact")
            click("menu")
            click("settings")
            snap("compact-settings")
            click("close")
            p.locator("[data-a=actions]").first.click()
            click("archive")
            click("close")
            assert sum(x["archive"] for x in c.e.rows.values()) == 1
            p.locator("[data-a=actions]").first.click()
            click("archive")
            click("commit")
            wait()
            expect(p.locator("#count")).to_have_text("10")
            assert not errors, errors
            print(
                "PASS UI: desktop, compact, mixed review, search, preview, rename/undo, move, stats, settings, archive cancel/confirm."
            )
        except:
            print(errors, p.locator("body").inner_text()[-500:])
            snap("failure")
            raise
        finally:
            b.close()
            srv.shutdown()
            srv.server_close()
            c.e.close()


if __name__ == "__main__":
    test()
