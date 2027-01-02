import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "plugins/shangzi-sessions")
)
from app import Controller, create_server, request
from bridge import RPC, Native
from engine import CATS, Engine, title
from sample import Sample


class Tests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.n = Sample()
        self.e = Engine(self.n, self.dir.name)
        self.e.sync()
        self.n.seed(self.e)
        self.i = "sample-01"

    def tearDown(self):
        self.e.close()
        self.dir.cleanup()

    def apply(self, op, value=None, ids=None, **kw):
        p = self.e.propose(op, ids or [self.i], value)
        result = self.e.commit(p["ticket"], **kw)
        self.assertFalse(result.get("failed"), result)
        return result

    def test_text_and_filters(self):
        e = self.e
        self.assertEqual(
            [x["id"] for x in e.search(q="屋顶颜色", scope="body")], ["sample-00"]
        )
        self.assertEqual(len(e.search(q="颜色", scope="body")), 1)
        self.assertEqual(e.search(q="屋顶颜色", scope="title"), [])
        self.assertEqual(
            len(e.search(q="体育场", kind="生图", locked=False, project="青岚体育场")),
            1,
        )
        self.assertEqual(e.search(start="2099-01-01"), [])
        self.assertEqual(len(e.search(archive=True)), 1)
        self.assertEqual(len(e.search(tag="待确认")), 3)

    def test_incremental(self):
        i = self.i
        n = self.n
        e = self.e
        n.msg[i].append(["用户", "正文里才有的测试"])
        n.rows[i]["updated"] += 5
        e.sync()
        self.assertEqual(len(e.search(q="正文里")), 1)
        e.sync()
        self.assertEqual(e.snapshot({})["indexed"], 12)
        p = e.propose("clear")
        self.assertTrue(e.search(q="正文里"))
        e.commit(p["ticket"])
        self.assertFalse(e.search(q="正文里"))
        e.sync()
        self.assertFalse(e.search(q="正文里"))
        e.sync(rebuild=True)
        self.assertTrue(e.search(q="正文里"))
        self.assertTrue(e.rows["sample-02"]["locked"])
        del n.rows[i]
        e.sync()
        self.assertFalse(e.search(q="正文里"))

    def test_review(self):
        ids = ["sample-09", "sample-10", "sample-11"]
        p = self.e.propose("adopt", ids)
        self.assertFalse(self.e.rows[ids[0]]["managed"])
        res = self.e.commit(p["ticket"], ids[:2], {ids[1]: "保留手动"})
        self.assertEqual(res["done"], 3)
        self.assertEqual([self.e.rows[i]["locked"] for i in ids], [False, True, True])
        self.assertEqual(self.n.rows[ids[1]]["name"], "保留手动")
        with self.assertRaises(ValueError):
            self.e.commit(p["ticket"])

    def test_conflict(self):
        ids = ["sample-01", "sample-02", "sample-03"]
        p = self.e.propose("section", ids, "report")
        self.n.rows[ids[0]]["name"] = "手动更改"
        r = self.e.commit(p["ticket"])
        self.assertEqual(r["done"], 2)
        self.assertTrue(self.e.rows[ids[0]]["locked"])
        self.assertEqual(len(r["failed"]), 1)

    def test_pin(self):
        self.apply("pin")
        self.assertEqual(self.e.rows[self.i]["original"], "venue")
        self.e.group("改组", "venue")
        self.apply("unpin")
        self.assertEqual(self.n.get(self.i)["section"], "venue")
        self.apply("pin")
        del self.n.groups["venue"]
        self.assertTrue(self.apply("unpin")["notes"])
        self.assertIsNone(self.n.get(self.i)["section"])

    def test_undo(self):
        prev = self.n.get(self.i)["name"]
        self.apply("name", "测试")
        self.assertTrue(self.e.rows[self.i]["locked"])
        self.apply("undo", self.e.logs()[0]["seq"])
        self.assertEqual(self.n.get(self.i)["name"], prev)
        self.apply("section", "dev")
        self.apply("undo", self.e.logs()[0]["seq"])
        self.assertEqual(self.n.get(self.i)["section"], "venue")

    def test_tags_and_export(self):
        self.apply("tag", {"name": "标签", "color": "#1234ab"})
        self.assertEqual(len(self.e.rows[self.i]["tags"]), 2)
        self.apply("untag", "标签")
        self.assertEqual(len(self.e.rows[self.i]["tags"]), 1)
        self.assertIn("核对展廊", self.apply("export")["text"])
        self.assertEqual(len(self.e.listing_csv([self.i])["text"].splitlines()), 2)

    def test_archive(self):
        self.apply("archive")
        self.assertTrue(self.n.get(self.i)["archive"])
        self.apply("restore")
        self.assertFalse(self.n.get(self.i)["archive"])
        p = self.e.propose("archive", [self.i])
        self.n.rows["sample-00"]["parent"] = self.i
        self.assertTrue(self.e.commit(p["ticket"])["failed"])
        self.assertFalse(self.n.get(self.i)["archive"])

    def test_first_naming_does_not_keep_provisional_title(self):
        i = "sample-09"
        self.e.rows[i].update(managed=True, last="")
        self.n.details[i]["changed"] = False
        self.assertTrue(
            next(t for t in self.e.snapshot({})["rows"] if t["id"] == i)["needsName"]
        )
        self.e.auto(i)
        self.assertEqual(self.n.get(i)["name"], "📁 文件｜整理项目资料")
        self.assertFalse(
            next(t for t in self.e.snapshot({})["rows"] if t["id"] == i)["needsName"]
        )

    def test_refresh_finds_new_and_preserves_locks(self):
        i = "new-one"
        self.n.rows[i] = dict(self.n.rows[self.i], id=i, name="新增示例标题")
        self.n.msg[i] = [["用户", "提取汇报图"]]
        self.assertEqual(self.e.sync()["added"], [i])
        self.assertEqual(self.e.sync()["added"], [])
        self.n.rows[i]["name"] = "我自己修改的标题"
        self.assertEqual(self.e.sync()["updated"], [i])
        t = next(x for x in self.e.snapshot({})["rows"] if x["id"] == i)
        self.assertTrue(t["needsName"] and t["locked"])
        self.e.auto(i)
        self.assertEqual(self.n.get(i)["name"], "我自己修改的标题")

    def test_automatic(self):
        self.e.configure(dict(cats=CATS, active=True, minutes=1))
        before = self.n.get(self.i)["name"]
        self.n.msg[self.i].append(["用户", "微调"])
        self.n.details[self.i].update(task="换色", changed=False)
        self.e.auto(self.i)
        self.assertEqual(self.n.get(self.i)["name"], before)
        self.n.msg[self.i].append(["用户", "生成汇报PPT"])
        self.n.details[self.i].update(task="制作汇报", kind="PPT", changed=True)
        self.e.auto(self.i)
        self.assertIn("📊 PPT", self.n.get(self.i)["name"])
        self.apply("name", "人工锁定")
        self.n.msg[self.i].append(["用户", "做图"])
        self.e.auto(self.i)
        self.assertEqual(self.n.get(self.i)["name"], "人工锁定")
        self.apply("unlock")
        self.e.auto(self.i)
        self.assertNotEqual(self.n.get(self.i)["name"], "人工锁定")
        self.n.msg[self.i].append(["用户", "限额测试"])
        self.n.classify = lambda *a: 1 / 0
        b = self.n.get(self.i)["name"]
        with self.assertRaises(ValueError):
            self.e.auto(self.i)
        self.assertEqual(self.n.get(self.i)["name"], b)

    def test_categories(self):
        for g in self.n.details.values():
            msg = [("用户", g["project"])]
            self.assertIn(g["kind"] + "｜", title(g, CATS, msg)["name"])
            self.assertFalse(title(g, CATS, [])["project"])
        self.e.configure(dict(cats=[["🌳", "景观", "绿地"]], active=False, minutes=12))
        self.e.close()
        self.e = Engine(self.n, self.dir.name)
        self.assertEqual(self.e.opts["cats"][0][1], "景观")
        self.assertEqual(self.e.opts["minutes"], 12)

    def test_skip_confirmations_and_archived(self):
        self.n.classify = lambda *a: self.fail("不应请求模型")
        self.e.configure(dict(cats=CATS, active=True, minutes=1))
        self.n.msg[self.i].append(["用户", "好的，继续！"])
        self.e.auto(self.i)
        self.assertEqual(len(self.e.logs()), 0)
        p = self.e.propose("adopt", ["sample-08"])
        self.assertIn("已归档", p["entries"][0]["error"])
        self.assertEqual(self.e.snapshot({})["pending"], 3)
        self.e.auto("sample-08")

    def test_changed_between_windows(self):
        p = self.e.propose("name", [self.i], "来自旧窗口")
        self.apply("name", "用户刚刚手改")
        self.assertTrue(self.e.commit(p["ticket"])["failed"])
        self.assertEqual(self.n.get(self.i)["name"], "用户刚刚手改")

    def test_move_unpins(self):
        p = self.e.propose("section", ["sample-00"], "report")
        self.assertIn("取消置顶", p["entries"][0]["note"])
        self.assertEqual(self.e.commit(p["ticket"])["done"], 1)
        self.assertEqual(self.n.get("sample-00")["section"], "report")

    def test_http_access(self):
        c = Controller(Sample(), Path(self.dir.name) / "http")
        srv = create_server(c)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            self.assertTrue(request(c.url, "ping")["demo"])
            with self.assertRaises(ValueError):
                request(c.url + "wrong", "snapshot")
        finally:
            srv.shutdown()
            srv.server_close()
            c.e.close()

    def test_hook_simulation(self):
        native = Sample()
        i = "102d23d0-8000-4000-8000-70f03dd52301"
        for data in (native.rows, native.details, native.msg):
            data[i] = data.pop("sample-01")
        native.rows[i].update(id=i, name="临时标题")
        c = Controller(native, Path(self.dir.name) / "hooks")
        try:

            def run(event):
                j = c.event({"id": i, "event": event, "source": "startup"})
                for _ in range(60):
                    if c.jobs[j["job"]]["finished"]:
                        break
                    time.sleep(0.05)
                self.assertTrue(c.jobs[j["job"]]["finished"])
                self.assertFalse(c.e.last_error)

            run("SessionStart")
            self.assertTrue(c.e.rows[i]["managed"])
            run("Stop")
            self.assertIn("水上展廊", native.get(i)["name"])
            native.rows[i]["name"] = "由用户改名"
            run("Stop")
            self.assertTrue(c.e.rows[i]["locked"])
            self.assertEqual(native.get(i)["name"], "由用户改名")
        finally:
            c.e.close()

    def test_concurrent(self):
        t = self.e.propose("name", [self.i], "新名")["ticket"]
        results = []

        def act():
            try:
                results.append(self.e.commit(t)["done"])
            except ValueError:
                results.append(0)

        ts = [threading.Thread(target=act) for _ in range(2)]
        for t1 in ts:
            t1.start()
        for t1 in ts:
            t1.join()
        self.assertEqual(sorted(results), [0, 1])


class NativeSandbox(unittest.TestCase):
    @unittest.skipUnless(
        os.getenv("SZ_TEST_NATIVE") == "1",
        "set SZ_TEST_NATIVE=1 for isolated App Server tests",
    )
    def test_native(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("CODEX_HOME")
            os.environ["CODEX_HOME"] = tmp

            class Sandbox(Native):
                def __init__(self):
                    self.rpc = RPC()
                    self.key = "isolated"

                def check(self):
                    assert os.environ["CODEX_HOME"] == tmp

            n = Sandbox()
            e = Engine(n, Path(tmp) / "db")
            try:
                i = n.rpc.call(
                    "thread/start",
                    cwd=tmp,
                    ephemeral=False,
                    sandbox="read-only",
                    approvalPolicy="never",
                )["thread"]["id"]
                n.rpc.call(
                    "turn/start",
                    threadId=i,
                    input=[dict(type="text", text="青岚体育场 屋顶颜色")],
                )
                time.sleep(1.4)
                n.write(i, "name", "验收标题")
                for _ in range(20):
                    if list(n.listing()):
                        break
                    time.sleep(0.5)
                n.rpc.close()
                e.sync()
                self.assertEqual(list(e.rows), [i])
                self.assertTrue(e.search(q="屋顶颜色", scope="body"))
                groups = e.group("测试分组")
                g = next(k for k, v in groups.items() if v == "测试分组")
                for a, v, k, expected in [
                    ("name", "验收改名", "name", "验收改名"),
                    ("section", g, "section", g),
                    ("pin", None, "section", e.pin),
                    ("unpin", None, "section", g),
                    ("archive", None, "archive", True),
                    ("restore", None, "archive", False),
                ]:
                    out = e.commit(e.propose(a, [i], v)["ticket"])
                    self.assertFalse(out["failed"], out)
                    self.assertEqual(n.get(i)[k], expected)
            finally:
                e.close()
                if old is None:
                    os.environ.pop("CODEX_HOME")
                else:
                    os.environ["CODEX_HOME"] = old


if __name__ == "__main__":
    unittest.main(verbosity=2)
