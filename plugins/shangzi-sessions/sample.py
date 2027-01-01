"""Fictional records for the isolated demo and automated tests, never mixed with a live database."""

from engine import CATS, digest, now


class Sample:
    key = "example"
    demo = True

    def __init__(self):
        self.authorized = True
        self.rows = {}
        self.msg = {}
        self.details = {}
        self.groups = {
            "pinned": "Pinned",
            "venue": "场馆设计",
            "report": "方案汇报",
            "dev": "工具开发",
        }
        for j, (kind, p, s, h, g) in enumerate(
            [
                (
                    0,
                    "青岚体育场",
                    "屋顶材质优化",
                    "保留视角，屋顶颜色再蓝一点，减少反光。",
                    "pinned",
                ),
                (
                    1,
                    "云汀湖公园",
                    "水上展廊深化",
                    "核对展廊两端的标高，保留原模型。",
                    "venue",
                ),
                (2, "星河剧院", "交通分析", "新增停车场步行距离分析图。", "report"),
                (
                    4,
                    "青岚体育场",
                    "节能措施分析",
                    "核对遮阳与自然采光的设计措施。",
                    "venue",
                ),
                (6, "滨水广场", "设计说明", "整理公共空间的设计说明。", None),
                (8, "", "PPT 模板清洗", "增加原稿总览和逐页预览。", "dev"),
                (7, "Codex", "会话管理", "设计本地全文检索和批量操作。", "dev"),
                (5, "枫港基地", "滨江案例研究", "比较不同的滨江公共空间。", None),
                (3, "青岚体育场", "夜景方案", "梳理两版方案。", "venue"),
                (9, "", "整理项目资料", "按阶段整理文件。", None),
                (10, "", "英语阅读", "整理本周阅读词汇。", None),
                (11, "", "会议备忘", "记录下一步事项。", None),
            ]
        ):
            i = "sample-%02d" % j
            icon, k, _ = CATS[kind]
            name = icon + " " + k + "｜" + (p + "｜" if p else "") + s
            self.details[i] = dict(kind=k, project=p, task=s, summary=h, changed=True)
            ts = (
                now()
                - [
                    100,
                    1870,
                    6200,
                    14400,
                    63000,
                    107000,
                    155000,
                    218000,
                    307000,
                    510000,
                    710000,
                    1610000,
                ][j]
            )
            self.rows[i] = dict(
                id=i,
                name=name if j < 9 else s,
                preview=h,
                created=ts - 100,
                updated=ts,
                folder=k,
                archive=j == 8,
                parent=None,
                busy=False,
                section=g,
            )
            self.msg[i] = [["用户", p + " " + h], ["助手", "已整理" + s + "的要点。"]]

    def check(self):
        pass

    def close(self):
        pass

    def listing(self, ids=None):
        return [t.copy() for i, t in self.rows.items() if ids is None or i in ids]

    def get(self, i):
        return self.rows[i].copy()

    def sections(self):
        return [dict(id=i, name=n) for i, n in self.groups.items()]

    def messages(self, i):
        return self.msg[i]

    def descendants(self, i):
        return [t.copy() for t in self.rows.values() if t["parent"] == i]

    def group(self, name, sid=None):
        self.groups[sid or "g" + str(len(self.groups))] = name

    def write(self, i, a, v):
        self.rows[i][a] = v

    def models(self):
        return [
            dict(
                model="gpt-6-luna",
                label="GPT-6 Luna",
                efforts=["low", "medium", "high", "xhigh", "max"],
                speeds=["standard", "fast"],
            ),
            dict(
                model="gpt-6.2-sol",
                label="GPT-6.2 Sol",
                efforts=["low", "medium", "high"],
                speeds=["standard"],
            ),
        ]

    def classify(self, msg, cats, old, choice):
        return next(d.copy() for i, d in self.details.items() if self.msg[i] == msg)

    def seed(self, e):
        if e.load("seed", False):
            return
        with e.lock:
            for j, (i, d) in enumerate(self.details.items()):
                t = e.rows[i]
                t.update(
                    kind=d["kind"],
                    project=d["project"],
                    summary=d["summary"],
                    managed=j < 9,
                    locked=j == 2,
                    last=digest(self.msg[i]),
                )
                if j == 0:
                    t.update(original="venue", tags={"深化": "#007f75"})
                if j in (1, 3, 4):
                    t.update(tags={"待确认": "#c27b25"})
                if j == 2:
                    t.update(tags={"定稿": "#5f64bf"})
                e.save(t)
            e.setting("seed", True)
