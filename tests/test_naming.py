"""v1.1 model isolation, migration, and restart-safe pause tests. No network calls."""

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "plugins/shangzi-sessions")
)
from app import Controller
from bridge import classify
from engine import CATS, Engine
from naming import DEFAULT, NamingUnavailable, catalog, check_worker
from sample import Sample

CUSTOM = dict(model="gpt-6.2-sol", effort="medium", speed="standard")


class NamingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.n = Sample()
        self.e = Engine(self.n, self.temp.name)
        self.e.sync()
        self.n.seed(self.e)
        self.items = ["sample-09", "sample-10", "sample-11"]
        self.call = Mock(wraps=self.n.classify)
        self.n.classify = self.call

    def tearDown(self):
        self.e.close()

    def reopen(self):
        self.e.close()
        self.e = Engine(self.n, self.temp.name)

    def test_migrate_no_retitle(self):
        o = dict(self.e.opts, minutes=61, active=False, index=False, cats=CATS[:3])
        del o["naming"]
        self.e.setting("options", o)
        self.reopen()
        self.assertEqual(self.e.opts, {**o, "naming": DEFAULT})
        self.e.sync()
        for i in self.e.rows:
            self.e.auto(i)
        self.call.assert_not_called()
        self.assertEqual(self.e.logs(), [])

    def test_catalog_and_rejected_combinations(self):
        one = dict(
            model="a",
            supportedReasoningEfforts=[dict(reasoningEffort="low")],
            serviceTiers=[dict(id="priority")],
        )
        rows = catalog(
            [
                one,
                dict(one, hidden=True),
                dict(one, model="b", defaultServiceTier="priority"),
            ]
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["speeds"], ["standard", "fast"])
        self.assertEqual(rows[1]["speeds"], ["fast"])
        for opts in [
            dict(DEFAULT, speed="turbo"),
            dict(CUSTOM, speed="fast"),
            dict(DEFAULT, model="absent"),
            dict(DEFAULT, effort="ultra"),
        ]:
            with self.assertRaises(NamingUnavailable):
                self.e.configure({**self.e.opts, "naming": opts})
        self.assertEqual(self.e.opts["naming"], DEFAULT)

    def test_custom_applies_to_manual_and_auto(self):
        self.e.configure({**self.e.opts, "naming": CUSTOM})
        self.reopen()
        for op in ["adopt", "ai"]:
            self.e.propose(op, self.items[:1])
        self.n.msg["sample-01"].append(["用户", "生成汇报材料"])
        self.e.auto("sample-01")
        self.assertEqual([x.args[3] for x in self.call.call_args_list], [CUSTOM] * 3)

    def test_interrupted_batch_after_restart(self):
        # 100 sessions, stop at the first unavailable model on number 30.
        base = self.n.get("sample-09")
        ids = [f"t-{j:03}" for j in range(100)]
        for i in ids:
            self.n.rows[i] = dict(base, id=i, name=i)
            self.n.msg[i] = [["用户", f"{i} 整理图纸"]]
            self.n.details[i] = dict(self.n.details["sample-09"], task=i)
        self.e.sync()
        real = self.call._mock_wraps

        def fail_on_30(*a):
            if self.call.call_count == 30:
                raise NamingUnavailable("额度不足")
            return real(*a)

        self.call.side_effect = fail_on_30
        info = self.e.propose("adopt", ids)["paused"]
        self.assertEqual((info["done"], info["ready"], info["total"]), (29, 29, 100))
        self.assertEqual(len(info["entries"]), 29)
        self.assertEqual(self.call.call_count, 30)
        self.reopen()
        self.assertEqual(self.e.snapshot({})["paused"]["reason"], "额度不足")
        self.e.propose("ai", ids)
        self.e.auto("sample-00")
        self.assertEqual(self.call.call_count, 30)
        self.assertTrue(self.e.search(q="整理图纸"))
        self.assertEqual(
            self.e.commit(self.e.propose("name", ["sample-01"], "手动改名")["ticket"])[
                "done"
            ],
            1,
        )
        self.e.configure({**self.e.opts, "naming": CUSTOM})
        plan = self.e.resume(info["token"])
        self.assertEqual(self.call.call_count, 101)
        self.assertEqual(self.call.call_args_list[30].args[2], ids[29])
        self.assertEqual(self.call.call_args_list[30].args[3], CUSTOM)
        self.assertEqual(
            [e["target"] for e in plan["entries"][:29]],
            [e["target"] for e in info["entries"]],
        )
        self.assertTrue(all(e["choice"] == DEFAULT for e in plan["entries"][:29]))
        self.assertEqual(len(plan["entries"]), 100)
        self.assertIsNone(self.e.paused)
        self.assertTrue(all(self.n.get(i)["name"] == i for i in ids))
        with self.assertRaises(ValueError):
            self.e.resume(info["token"])

    def test_recheck_changed_text_after_pause(self):
        self.call.side_effect = [
            dict(self.n.details["sample-09"]),
            NamingUnavailable("停"),
        ]
        info = self.e.propose("ai", self.items)["paused"]
        self.n.msg["sample-09"].append(["用户", "新增任务"])
        self.call.side_effect = None
        plan = self.e.resume(info["token"])
        self.assertEqual(self.call.call_count, 5)
        self.assertEqual(len(plan["entries"]), 3)

    def test_no_fallback_even_if_model_disappears(self):
        self.n.models = lambda: []
        info = self.e.propose("ai", self.items)["paused"]
        self.call.assert_not_called()
        self.assertEqual(info["ready"], 0)
        again = self.e.resume(info["token"])["paused"]
        self.assertNotEqual(info["token"], again["token"])
        self.call.assert_not_called()
        self.e.resume(again["token"], discard=True)
        self.reopen()
        self.assertIsNone(self.e.paused)

    def test_timed_and_event_blocked_until_manual_resume(self):
        self.e.close()
        c = Controller(self.n, self.temp.name)
        self.e = c.e
        i = "sample-00"
        self.n.msg[i].append(["用户", "新的场馆分析"])
        self.n.rows[i]["updated"] = int(time.time())
        self.call.side_effect = NamingUnavailable("模型暂不可用")
        c.tick()
        for _ in range(100):
            if c.e.paused and not c.work.locked():
                break
            time.sleep(0.03)
        self.assertTrue(self.e.paused["auto"])
        self.assertEqual(self.call.call_count, 1)
        c.tick()
        self.e.auto(i)
        self.assertEqual(self.call.call_count, 1)
        self.call.side_effect = None
        self.e.resume(self.e.paused["token"])
        self.assertEqual(self.call.call_count, 2)
        self.assertFalse(self.e.paused)
        self.e.auto(i)
        self.assertEqual(self.call.call_count, 2)

    def test_worker_flags_and_mismatch(self):
        def fake(cmd, **kw):
            Path(cmd[cmd.index("-o") + 1]).write_text(
                json.dumps(self.n.details["sample-09"]), "utf8"
            )
            return Mock(
                returncode=0, stderr=b"model: gpt-6-luna\nreasoning effort: low\n"
            )

        with (
            patch("bridge.sp.run", side_effect=fake) as run,
            patch("bridge.executable", return_value="codex"),
        ):
            for speed in ("standard", "fast"):
                classify(self.n.msg["sample-09"], CATS, "", dict(DEFAULT, speed=speed))
                cmd = run.call_args.args[0]
                self.assertEqual(cmd[cmd.index("--model") + 1], "gpt-6-luna")
                self.assertEqual(cmd[cmd.index("--effort") + 1], "low")
                for flag in ["--ignore-user-config", "--ephemeral", "--no-subagents"]:
                    self.assertIn(flag, cmd)
                self.assertEqual("--service-tier" in cmd, speed == "fast")
                self.assertEqual("priority" in cmd, speed == "fast")
        with self.assertRaises(NamingUnavailable):
            check_worker("model: gpt-6.3-astra\n", DEFAULT)


if __name__ == "__main__":
    unittest.main()
