import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "plugins/shangzi-sessions")
)
import chatgpt
from app import Controller
from sample import Sample


def project_fixture(n=4):
    group = str(uuid.uuid4())
    ts = int(time.time())
    items = [
        dict(
            id=str(uuid.uuid4()),
            projectId="example-project",
            project="虚构技术项目",
            title=("Branch · " if j == 0 else "分支 · " if j == 1 else "")
            + "测试标题"
            + str(j),
            createdAt=ts - 60,
            updatedAt=ts,
            section="pinned" if j == 0 else group if j == 1 else None,
        )
        for j in range(n)
    ]
    return dict(items=items, groups={group: "研究组"}, total=n, complete=True, offset=0)


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.n = Sample()
        self.c = Controller(self.n, self.tmp.name)
        self.e = self.c.e
        self.e.sync()
        self.batch = project_fixture()
        self.i = "chatgpt:" + self.batch["items"][0]["id"]
        self.write = Mock(side_effect=AssertionError("cloud write"))
        self.n.write = self.write
        self.import_data()

    def tearDown(self):
        self.write.assert_not_called()
        self.e.close()
        self.tmp.cleanup()

    def import_data(self):
        return self.c.dispatch(dict(method="chatgpt_upload", params=self.batch))

    def test_94_chunked(self):
        b = project_fixture(94)
        first = self.c.dispatch(
            dict(method="chatgpt_upload", params=dict(offset=0, items=b["items"][:50]))
        )
        self.assertEqual(self.e.snapshot({})["cloudCount"], 4)
        b.update(offset=50, batch=first["batch"], items=b["items"][50:])
        self.batch = b
        self.assertEqual(self.import_data()["imported"], 94)
        self.e.sync()
        self.assertEqual(len(self.e.search(source="chatgpt")), 94)
        self.assertEqual(len(self.e.search(source="codex")), 12)

    def test_partial_sync_invalid(self):
        self.batch["items"][0]["body"] = "should be rejected"
        with self.assertRaises(ValueError):
            self.import_data()
        self.batch["items"][0].pop("body")
        self.batch.update(total=6)
        with self.assertRaises(ValueError):
            self.import_data()
        self.assertEqual(self.e.snapshot({})["cloudCount"], 4)

    def test_search_and_preview(self):
        self.e.sync(rebuild=True)
        self.assertEqual(len(self.e.search(q="虚构技术项目")), 4)
        self.assertEqual(self.e.search(q="虚构技术项目", scope="body"), [])
        self.assertEqual(len(self.e.search(branches=True)), 2)
        self.assertTrue(self.e.search(pinned=True, source="chatgpt"))
        self.assertEqual(self.e.preview(self.i)["messages"], [])
        self.assertEqual(self.e.snapshot({})["indexed"], 12)
        self.assertEqual(
            self.e.db.execute(
                "select count(*) from body where id like 'chatgpt:%'"
            ).fetchone()[0],
            0,
        )

    def test_branch_draft_confirmation(self):
        old = self.e.rows[self.i]["name"]
        self.c.dispatch(
            dict(
                method="rename",
                params=dict(
                    id=self.i,
                    name="分支 · 新标题",
                    expected=old,
                    updated=self.e.rows[self.i]["updated"],
                ),
            )
        )
        self.assertEqual(self.e.rows[self.i]["name"], old)
        self.assertEqual(chatgpt.drafts(self.e)[0]["title"], "分支 · 新标题")
        self.import_data()
        self.assertEqual(len(chatgpt.drafts(self.e)), 1)
        self.batch["items"][0]["title"] = "分支 · 新标题"
        self.import_data()
        self.assertEqual(chatgpt.drafts(self.e), [])
        self.assertTrue(self.e.rows[self.i]["locked"])

    def test_auto_isolation_and_ai(self):
        self.n.messages = Mock(side_effect=AssertionError("read cloud body"))
        self.n.classify = Mock(
            return_value=dict(kind="开发", task="文档整理", project="虚构技术项目")
        )
        self.e.auto(self.i)
        self.n.classify.assert_not_called()
        p = self.e.propose("ai", [self.i])
        self.assertTrue(p["entries"][0]["target"].startswith("分支 · "))
        self.assertEqual(
            p["entries"][0]["target"], p["entries"][0]["suggestion"]["name"]
        )
        self.assertEqual(self.e.commit(p["ticket"])["done"], 1)
        self.assertEqual(len(chatgpt.drafts(self.e)), 1)
        self.batch["items"][0]["title"] = "外部变更"
        self.assertEqual(self.import_data()["conflicts"], 1)
        self.assertEqual(len(chatgpt.drafts(self.e)), 0)
        self.n.messages.assert_not_called()
        with self.assertRaises(ValueError):
            self.e.propose("archive", [self.i])
        with self.assertRaises(ValueError):
            self.e.propose("ai", [self.i, "sample-00"])

    def test_local_branch(self):
        self.n.rows["sample-00"]["branch"] = True
        self.e.sync()
        p = self.e.propose("name", ["sample-00"], "Branch · 分支 · 测试")
        self.assertEqual(p["entries"][0]["target"], "分支 · 测试")

    def test_smart_branch_titles(self):
        ids = ["chatgpt:" + x["id"] for x in self.batch["items"][:3]]
        self.n.classify = Mock(
            side_effect=[
                dict(kind="开发", task=task, project="虚构技术项目")
                for task in ["Branch · 分支 · 编写规格", "编写规格", "编写规格"]
            ]
        )
        plan = self.e.propose("ai", ids)
        base = "💻 开发｜虚构技术项目｜编写规格"
        names = ["分支 · " + base, "分支 · " + base, base]
        self.assertEqual([e["suggestion"]["name"] for e in plan["entries"]], names)
        self.assertEqual([e["target"] for e in plan["entries"]], names)
        self.e.commit(plan["ticket"], edits={ids[1]: base})
        self.assertEqual([d["title"] for d in chatgpt.drafts(self.e)], names)

    def test_auto_branch_keeps_topic_but_labels_fork(self):
        i = "sample-01"
        self.n.rows[i]["branch"] = True
        self.e.sync()
        self.n.seed(self.e)
        old = self.e.rows[i]["name"]
        self.n.classify = Mock(
            return_value=dict(kind="开发", task="标题不应替换", changed=False)
        )
        self.n.write = Sample.write.__get__(self.n)
        for text in ["调整屋面材质", "再调颜色"]:
            self.n.msg[i].append(["用户", text])
            self.e.auto(i)
            self.assertEqual(self.n.get(i)["name"], "分支 · " + old)
        self.assertEqual(
            sum(log["old"]["name"] != log["new"]["name"] for log in self.e.logs()), 1
        )

    def test_branch_preview_when_resuming(self):
        ids = ["chatgpt:" + x["id"] for x in self.batch["items"][:2]]
        result = dict(kind="开发", task="编写规格")
        self.n.classify = Mock(side_effect=[result, RuntimeError("offline"), result])
        paused = self.e.propose("ai", ids)["paused"]
        self.e.paused["entries"][0]["suggestion"]["name"] = "💻 开发｜编写规格"
        plan = self.e.resume(paused["token"])
        self.assertEqual(self.n.classify.call_count, 3)
        for e in plan["entries"]:
            self.assertEqual(e["suggestion"]["name"], "分支 · 💻 开发｜编写规格")
            self.assertEqual(e["target"], e["suggestion"]["name"])


if __name__ == "__main__":
    unittest.main()
