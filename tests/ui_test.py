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
            # Drop the second call, verify the first suggestion is retained and the rest is suspended.
            original = c.e.n.classify
            calls = []

            def fail_once(msg, cats, old, choice):
                calls.append(old)
                if len(calls) == 2:
                    raise RuntimeError("simulated failure")
                return original(msg, cats, old, choice)

            c.e.n.classify = fail_once
            click("adopt")
            expect(p.locator(".held")).to_have_count(1)
            assert len(calls) == 2
            click("close")
            click("paused")
            click("resume")
            expect(p.locator("[data-edit]")).to_have_count(3)
            assert len(calls) == 4 and calls[1] == calls[2]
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
            expect(peer.locator("[data-edit]").first).to_have_value(
                "📁 文件｜项目资料分期归档"
            )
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
            expect(p.locator(".info b").first).to_have_text(
                "生图｜青岚体育场｜屋顶定稿"
            )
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
            expect(p.locator("#model")).to_have_value("gpt-6-luna")
            expect(p.locator("#effort")).to_have_value("low")
            expect(p.locator("#speed")).to_have_value("standard")
            snap("model-settings")
            p.select_option("#speed", "fast")
            expect(p.locator("#costNote")).to_contain_text("额外消耗")
            p.select_option("#model", "gpt-6.2-sol")
            expect(p.locator("#speed option")).to_have_count(1)
            p.select_option("#effort", "medium")
            click("save")
            wait()
            click("settings")
            expect(p.locator("#model")).to_have_value("gpt-6.2-sol")
            expect(p.locator("#effort")).to_have_value("medium")
            click("defaults")
            expect(p.locator("#model")).to_have_value("gpt-6-luna")
            expect(p.locator("#speed")).to_have_value("standard")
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
            from test_chatgpt import project_fixture

            data = project_fixture()
            c.dispatch(dict(method="chatgpt_upload", params=data))
            p.reload()
            p.locator('[data-a="source"][data-v="chatgpt"]').click()
            expect(p.locator("#count")).to_have_text("4")
            expect(p.locator(".row .branch")).to_have_count(2)
            snap("cloud-compact")
            p.locator("#q").fill("虚构技术项目")
            expect(p.locator("#count")).to_have_text("4")
            p.locator(".row .info").first.click()
            expect(p.locator("#dialog")).to_contain_text("正文需通过")
            click("name")
            p.locator("#val").fill("改名预览")
            click("submit")
            wait()
            drafts = c.dispatch(dict(method="chatgpt_drafts"))
            assert len(drafts) == 1 and drafts[0]["title"] == "分支 · 改名预览"
            click("cloudSubmit")
            expect(p.locator("#instruction")).to_have_value(
                "使用 $shangzi-sessions 查看会话库中待提交的 ChatGPT 改名草稿，逐项核对原名和建议，等我确认后再提交。"
            )
            click("close")
            p.set_viewport_size({"width": 1200, "height": 810})
            p.locator('[data-a="tab"][data-v="branches"]').click()
            expect(p.locator("#count")).to_have_text("2")
            snap("cloud-branches")
            p.set_viewport_size({"width": 824, "height": 850})
            p.locator('[data-a=source][data-v=""]').click()
            expect(p.locator("#count")).to_have_text("14")
            i = "sample-new"
            c.e.n.rows[i] = dict(
                c.e.n.rows["sample-01"],
                id=i,
                updated=int(__import__("time").time()) + 1,
                name="青岚湖展览中心 PPT 方案效果图提取",
            )
            c.e.n.msg[i] = [["用户", "提取演示文稿中的效果图"]]
            c.e.n.details[i] = dict(
                kind="PPT",
                project="",
                task="方案效果图提取",
                summary="提取图纸",
                changed=False,
            )
            click("localRefresh")
            wait()
            expect(p.locator("#count")).to_have_text("15")
            expect(p.locator("#refreshResult")).to_contain_text("本地新增 1")
            expect(p.locator(".fresh")).to_have_count(1)
            snap("local-refresh")
            c.e.n.rows[i]["name"] = "青岚湖展览中心 PPT 方案效果图提取（确认版）"
            click("sync")
            wait()
            expect(p.locator("#refreshResult")).to_contain_text("更新 1")
            expect(p.locator("[data-v=sample-new] .lockHint")).to_be_visible()
            snap("local-lock")
            p.locator("[data-v=sample-new][data-a=nameOne]").click()
            click("close")
            assert c.e.rows[i]["locked"]
            p.locator("[data-v=sample-new][data-a=nameOne]").click()
            click("unlockOne")
            expect(p.locator("[data-edit]")).to_have_value("📊 PPT｜方案效果图提取")
            click("commit")
            wait()
            assert c.e.n.rows[i]["name"] == "📊 PPT｜方案效果图提取"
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
