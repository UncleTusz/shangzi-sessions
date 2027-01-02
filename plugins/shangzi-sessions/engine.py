"""Local account-scoped index, title policy, and review-before-commit operations."""

import csv
import hashlib
import io
import json
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from subprocess import TimeoutExpired

import chatgpt as cloud
from naming import DEFAULT, NamingUnavailable, validate

CATS = [
    s.split(" ", 2)
    for s in """🎨 生图 效果图生成、图片修改
📐 建模 SketchUp、三维模型
📊 PPT 演示文稿、排版、模板清洗
🏗️ 设计 建筑设计、方案推敲
🌿 绿建 绿色建筑、节能分析
🔍 调研 案例研究、资料收集
📝 文案 设计说明、报告撰写
💻 开发 软件开发、插件开发
🧩 技能 Skill 创建、优化
📁 文件 文件整理、格式转换
📚 学习 知识学习、问题解答
💬 其他 未匹配的工作类型""".splitlines()
]
LABELS = {
    "name": "改名",
    "section": "移动分组",
    "pin": "置顶",
    "unpin": "取消置顶",
    "archive": "归档",
    "restore": "恢复",
    "tag": "添加标签",
    "untag": "移除标签",
    "lock": "锁定标题",
    "unlock": "解锁标题",
    "ai": "智能命名",
    "undo": "撤销",
    "clear": "清除全文索引",
    "export": "导出对话正文",
    "adopt": "首次整理",
}


def enc(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def clean(x, n=120):
    if (
        not isinstance(x, str)
        or not x.strip()
        or len(x.strip()) > n
        or any(ord(c) < 32 for c in x)
    ):
        raise ValueError(f"请填写 1 至 {n} 个字符的单行文字")
    return x.strip()


def digest(x):
    return hashlib.sha256(enc(x).encode()).hexdigest()


def confirmation(text):
    text = re.sub(r"[\s,.!，。！~～、]+", "", text).casefold()
    return bool(
        re.fullmatch(
            r"(?:好的?|行|可以|嗯|收到|谢谢|感谢|继续|确认|没问题|同意|开始|ok|yes|thanks|goahead|你好|hi|hello){1,5}",
            text,
        )
    )


def now():
    return int(time.time())


def stamp(x):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(x))


def state(t):
    return {
        k: t.get(k)
        for k in (
            "name",
            "section",
            "archive",
            "locked",
            "original",
            "tags",
            "kind",
            "project",
            "summary",
            "managed",
            "last",
            *(["draft"] if cloud.is_cloud(t.get("id")) else []),
        )
    }


def safe_csv(x):
    return "'" + x if str(x).lstrip().startswith(("=", "+", "-", "@")) else x


def structured_title(name):
    # The desktop app can supply a rough title before our first naming pass.
    return bool(re.match(r"^\S+\s+[^｜\n]+｜\S", cloud.BRANCH.sub("", name or "")))


def needs_name(t):
    return (
        not cloud.is_cloud(t["id"])
        and not t["archive"]
        and (not t["managed"] or not structured_title(t["name"]))
    )


def title(g, cats, msg, row=None):
    icons = {c[1]: c[0] for c in cats}
    k = g["kind"]
    if k not in icons:
        raise ValueError("分类不在当前设置中")
    p = (g.get("project") or "").replace("｜", "").strip()[:40]
    if p and not any(p in s for _, s in msg):
        p = ""
    task = clean(g["task"].replace("｜", ""), 60)
    if row and (row.get("branch") or cloud.BRANCH.match(row.get("name") or "")):
        task = clean(cloud.BRANCH.sub("", task), 60)
    formatted = icons[k] + " " + k + "｜" + (p + "｜" if p else "") + task
    return {
        "name": cloud.branch_name(row, formatted) if row else formatted,
        "project": p,
        "kind": k,
        "summary": g.get("summary", "")[:160],
    }


class Engine:
    def __init__(self, native, path):
        self.n = native
        self.lock = threading.RLock()
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(
            self.path / "sessions.db", check_same_thread=False, isolation_level=None
        )
        self.db.executescript("""pragma journal_mode=WAL;
        pragma secure_delete=ON;
        create table if not exists kv(k text primary key,v text);
        create table if not exists rows(id text primary key,j text);
        create virtual table if not exists body using fts5(id UNINDEXED, content, tokenize='trigram');
        create table if not exists history(seq integer primary key,at integer,tid text,action text,prev text,post text,undone integer default 0);
        """)
        self.plans = {}
        self.groups = {}
        self.pin = None
        self.progress = ""
        self.opts = self.load(
            "options", dict(cats=CATS, minutes=30, active=True, index=True)
        )
        if "naming" not in self.opts:
            self.opts["naming"] = DEFAULT.copy()
            self.setting("options", self.opts)
            self.setting("lasttick", now())
        self.paused = self.load("naming_pause", None)
        # Account access is verified by Native. Pausing automatic work must not disable a manual request.
        self.n.authorized = True
        self.rows = {
            i: json.loads(s) for i, s in self.db.execute("select id,j from rows")
        }
        self.last_error = ""
        self.suggestions = {}
        self.warnings = []

    def load(self, k, default):
        r = self.db.execute("select v from kv where k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default

    def setting(self, k, v):
        self.db.execute("insert or replace into kv values(?,?)", (k, enc(v)))

    def save(self, t):
        self.db.execute("insert or replace into rows values(?,?)", (t["id"], enc(t)))
        self.rows[t["id"]] = t

    def close(self):
        with self.lock:
            self.db.close()
            self.n.close()

    def configure(self, options):
        with self.lock:
            cats = [
                [clean(a, 12), clean(b, 18), clean(c, 160)]
                for a, b, c in options["cats"]
            ]
            if not 1 <= len(cats) <= 80 or len({c[1] for c in cats}) != len(cats):
                raise ValueError("请保留至少一个分类，名称不能重复")
            minutes = int(options["minutes"])
            if not 1 <= minutes <= 1440:
                raise ValueError("检查间隔限 1 至 1440 分钟")
            if "naming" in options and options["naming"] != self.opts["naming"]:
                self.opts["naming"] = validate(options["naming"], self.n.models())
            self.opts.update(cats=cats, minutes=minutes, active=bool(options["active"]))
            self.setting("options", self.opts)
            return self.opts

    def sections(self):
        sections = self.n.sections()
        self.groups = {s["id"]: s["name"] for s in sections}
        self.pin = next(
            (
                i
                for i in self.groups
                if i in ("pinned", "01984de2-8f74-7c91-a3b2-5c5e937cf318")
            ),
            None,
        )
        if not self.pin:
            self.pin = next(
                (
                    i
                    for i, s in self.groups.items()
                    if s in ("Pinned", "已置顶", "置顶")
                ),
                None,
            )

    def group(self, name, sid=None):
        with self.lock:
            self.sections()
            if sid and (sid not in self.groups or sid == self.pin):
                raise ValueError("分组已变化")
            name = clean(name, 40)
            if name in self.groups.values():
                raise ValueError("分组已存在")
            self.n.group(name, sid)
            self.sections()
            return self.groups

    def merge(self, m):
        i = m["id"]
        prev = self.rows.get(i)
        t = dict(
            prev
            or dict(
                locked=False,
                managed=False,
                kind="",
                project="",
                tags={},
                summary="",
                original=None,
                last="",
                indexed=None,
            )
        )
        if prev:
            if prev["name"] != m["name"] and (
                prev["name"] or not t["managed"] or t["last"]
            ):
                t.update(locked=True, managed=True)
            if m["section"] == self.pin and self.pin and prev["section"] != self.pin:
                t["original"] = prev["section"]
            if m["section"] != self.pin:
                t["original"] = None
        t.update(m)
        t["source"] = "codex"
        t["branch"] = bool(t.get("branch") or cloud.BRANCH.match(t["name"] or ""))
        self.save(t)
        return t

    def sync(self, rebuild=False, only=None, progress=lambda s: None):
        if cloud.is_cloud(only):
            raise ValueError("ChatGPT 需要从 Codex 对话同步")
        self.n.check()
        with self.lock:
            self.sections()
            if rebuild:
                self.opts["index"] = True
                self.setting("options", self.opts)
                self.db.execute("delete from body")
                for t in self.rows.values():
                    t["indexed"] = None
                    self.save(t)
        data = list(self.n.listing([only] if only else None))
        if only and not data:
            for _ in range(4):
                time.sleep(0.65)
                data = list(self.n.listing([only]))
                if data:
                    break
            if not data:
                return dict(count=0, failures=0)
        self.n.check()
        ids = {m["id"] for m in data}
        bad = 0
        with self.lock:
            for i in set(self.rows) - ids if not only else ({only} - ids):
                if cloud.is_cloud(i):
                    continue
                self.db.execute("delete from body where id=?", (i,))
                self.db.execute("delete from rows where id=?", (i,))
                self.rows.pop(i, None)
            added, updated = [], []
            for m in data:
                previous = self.rows.get(m["id"])
                if not m["archive"]:
                    if not previous or previous["archive"]:
                        added.append(m["id"])
                    elif any(
                        previous.get(key) != m.get(key)
                        for key in ("name", "updated", "section", "folder")
                    ):
                        updated.append(m["id"])
                self.merge(m)
        for j, m in enumerate(data, 1):
            i = m["id"]
            progress(f"正在同步 {j} / {len(data)}")
            with self.lock:
                t = self.rows.get(i)
                if (
                    not t
                    or not self.opts["index"]
                    or t["indexed"] == t["updated"]
                    or t["busy"]
                ):
                    continue
            try:
                lines = self.n.messages(i)
                with self.lock:
                    if not self.opts["index"] or i not in self.rows:
                        continue
                    self.db.execute("BEGIN")
                    try:
                        self.db.execute("delete from body where id=?", (i,))
                        self.db.execute(
                            "insert into body values(?,?)",
                            (i, "\n".join(s for _, s in lines)),
                        )
                        t = self.rows[i]
                        t["indexed"] = m["updated"]
                        self.save(t)
                        self.db.execute("COMMIT")
                    except Exception:
                        self.db.execute("ROLLBACK")
                        raise
            except Exception as e:
                bad += 1
                self.last_error = str(e)[:200]
        with self.lock:
            if not only:
                self.setting("synced", now())
        return dict(count=len(data), failures=bad, added=added, updated=updated)

    def search(self, q="", scope="all", **f):
        with self.lock:
            q = q.strip()[:300]
            hits = set()
            if q and scope != "title" and self.opts["index"]:
                if len(q) >= 3:
                    hits = {
                        i
                        for (i,) in self.db.execute(
                            "select id from body where body match ?",
                            ('"' + q.replace('"', '""') + '"',),
                        )
                    }
                else:
                    hits = {
                        i
                        for (i,) in self.db.execute(
                            "select id from body where instr(lower(content),lower(?))>0",
                            (q,),
                        )
                    }
            found = []
            for t in self.rows.values():
                if f.get("source") and t.get("source", "codex") != f["source"]:
                    continue
                if f.get("drafts") and not t.get("draft"):
                    continue
                if f.get("branches") and not t.get("branch"):
                    continue
                d = stamp(t["updated"])[:10]
                if (
                    q
                    and t["id"] not in hits
                    and (
                        scope == "body"
                        or q.casefold()
                        not in (
                            (t["name"] or t["preview"])
                            + (
                                " " + t["folder"]
                                if cloud.is_cloud(t["id"]) and scope != "title"
                                else ""
                            )
                        ).casefold()
                    )
                ):
                    continue
                if f.get("start") and d < f["start"] or f.get("end") and d > f["end"]:
                    continue
                if f.get("tag") and f["tag"] not in t["tags"]:
                    continue
                if any(
                    f.get(k) and f[k] != t[k] for k in ("project", "folder", "kind")
                ):
                    continue
                if any(
                    isinstance(f.get(k), bool) and f[k] != t[k]
                    for k in ("locked", "archive", "managed")
                ):
                    continue
                if f.get("pinned") and (not self.pin or t["section"] != self.pin):
                    continue
                if f.get("section") and f["section"] not in (
                    t["section"],
                    t["original"],
                ):
                    continue
                row = t.copy()
                row["needsName"] = needs_name(t)
                if t["id"] in hits:
                    match = self.db.execute(
                        "select substr(content,max(1,instr(lower(content),lower(?))-25),110) from body where id=?",
                        (q, t["id"]),
                    ).fetchone()
                    if match:
                        row["match"] = match[0].replace("\n", " ")
                found.append(row)
            return sorted(found, key=lambda t: t["updated"], reverse=True)

    def snapshot(self, filters):
        with self.lock:
            return dict(
                rows=self.search(**filters),
                total=len(self.rows),
                groups={**self.load("chatgpt_groups", {}), **self.groups},
                localGroups=list(self.groups),
                cloudSynced=self.load("chatgpt_synced", 0),
                cloudCount=sum(cloud.is_cloud(i) for i in self.rows),
                drafts=sum(bool(t.get("draft")) for t in self.rows.values()),
                pin=self.pin,
                options=self.opts,
                paused=self.pause_info(),
                demo=self.n.demo,
                synced=self.load("synced", 0),
                error=self.last_error,
                pending=sum(
                    needs_name(t) and not t["locked"] and not t["busy"]
                    for t in self.rows.values()
                ),
                indexed=self.db.execute("select count(*) from body").fetchone()[0],
            )

    def logs(self):
        with self.lock:
            return [
                dict(
                    seq=s,
                    at=stamp(at),
                    id=i,
                    action=a,
                    old=json.loads(x),
                    new=json.loads(y),
                    undone=bool(u),
                )
                for s, at, i, a, x, y, u in self.db.execute(
                    "select * from history order by seq desc limit 500"
                )
            ]

    def preview(self, i):
        with self.lock:
            t = self.rows[i].copy()
        if cloud.is_cloud(i):
            return dict(row=t, messages=[])
        self.n.get(i)
        return dict(row=t, messages=self.n.messages(i)[-12:])

    def remember(self, op, data):
        with self.lock:
            self.plans = {
                k: v for k, v in self.plans.items() if now() - v["time"] < 7200
            }
            key = secrets.token_urlsafe(15)
            plan = dict(ticket=key, time=now(), op=op, label=LABELS[op], entries=data)
            self.plans[key] = plan
            return json.loads(enc(plan))

    def pause_info(self, details=False):
        with self.lock:
            p = self.paused
            if not p:
                return None
            info = dict(
                token=p["token"],
                reason=p["reason"],
                op=p["op"],
                auto=p["auto"],
                choice=p["choice"],
                total=len(p["ids"]),
                done=len(p["entries"]),
                ready=sum("suggestion" in e for e in p["entries"]),
            )
            if details:
                info["entries"] = [
                    dict(name=e["name"], target=e.get("target"), error=e.get("error"))
                    for e in p["entries"]
                ]
            return info

    def _pause(self, op, ids, data, auto, choice, exc):
        reason = "模型请求失败，请检查账号、网络或模型可用性"
        if isinstance(exc, NamingUnavailable):
            reason = str(exc)
        elif isinstance(exc, TimeoutExpired):
            reason = "模型请求超时"
        with self.lock:
            self.paused = dict(
                token=secrets.token_urlsafe(12),
                op=op,
                ids=ids,
                entries=data,
                reason=reason,
                auto=auto,
                choice=choice,
            )
            self.setting("naming_pause", self.paused)
            return {"paused": self.pause_info(True)}

    def _clear_pause(self):
        self.setting("naming_pause", None)
        self.paused = None

    def resume(self, token, progress=lambda s: None, discard=False):
        with self.lock:
            saved = self.paused
            if not saved or saved["token"] != token:
                raise ValueError("暂停任务已变化，请刷新面板")
            if discard:
                self._clear_pause()
                return {"discarded": True}
        # Keep the checkpoint until the resumed run finishes or saves a newer one.
        if saved["auto"]:
            if not self.opts["active"]:
                raise ValueError("请先在设置中启用自动命名，或结束本次任务")
            self.auto(saved["ids"][0], retry=saved)
            if self.paused is not saved:
                return {"paused": self.pause_info(True)}
            result = {"resumed": True}
        else:
            result = self.propose(
                saved["op"], saved["ids"], progress=progress, retry=saved
            )
        with self.lock:
            if self.paused is saved:
                self._clear_pause()
        return result

    def propose(
        self,
        op,
        ids=None,
        value=None,
        progress=lambda s: None,
        *,
        automatic=False,
        retry=None,
    ):
        if op not in LABELS:
            raise ValueError("未知操作")
        if op == "clear":
            return self.remember(op, [])
        ids = list(dict.fromkeys(ids or []))
        if not ids:
            raise ValueError("请先选择会话")
        has_cloud = any(map(cloud.is_cloud, ids))
        if has_cloud:
            if not all(map(cloud.is_cloud, ids)):
                raise ValueError("请分开选择 ChatGPT 和本地 Codex 会话，避免混合提交")
            if automatic or op not in ("ai", "name", "lock", "unlock", "tag", "untag"):
                raise ValueError("该操作需要在 Codex 对话中处理 ChatGPT 会话")
        with self.lock:
            if op in ("ai", "adopt") and self.paused is not retry:
                return {"paused": self.pause_info(True)}
            choice = self.opts["naming"].copy()
            cats = self.opts["cats"]
            self.sections()
            if op in ("pin", "unpin") and not self.pin:
                raise ValueError("未找到原生置顶分区")
        data = []
        saved = {e["id"]: e for e in retry["entries"]} if retry else {}
        for idx, i in enumerate(ids, 1):
            progress(f"{LABELS[op]} {idx} / {len(ids)}")
            with self.lock:
                if i not in self.rows:
                    data.append(dict(id=i, name="不可见会话", error="会话已移除"))
                    continue
                t = self.rows[i].copy()
            e = dict(
                id=i,
                base=state(t),
                updated=t["updated"],
                name=t["name"] or t["preview"],
                target=value,
            )
            try:
                if t["archive"] and op in ("ai", "adopt", "name"):
                    raise ValueError("已归档，恢复后才可命名")
                if op in ("ai", "adopt"):
                    if t["locked"]:
                        raise ValueError("已锁定，请先解锁")
                    if t["busy"]:
                        raise ValueError("会话进行中，稍后重试")
                    current = t if has_cloud else self.n.get(i)
                    if current["archive"]:
                        raise ValueError("已归档，跳过生成")
                    if current["name"] != t["name"]:
                        with self.lock:
                            self.merge(current)
                        raise ValueError("标题已变更，请重新核对")
                    msg = (
                        cloud.metadata_messages(t) if has_cloud else self.n.messages(i)
                    )
                    if not any(r == "用户" and not confirmation(s) for r, s in msg):
                        raise ValueError("缺少具体任务，保留原名")
                    prior = saved.get(i)
                    if (
                        prior
                        and prior.get("last") == digest(msg)
                        and prior["base"]["name"] == t["name"]
                    ):
                        # A paused batch from 1.2.0 may still have the unprefixed suggestion.
                        target = cloud.branch_name(t, prior["target"])
                        data.append(
                            {
                                **prior,
                                "base": e["base"],
                                "updated": current["updated"],
                                "target": target,
                                "suggestion": {**prior["suggestion"], "name": target},
                            }
                        )
                        continue
                    key = (i, digest([msg, cats, t["name"], choice]))
                    if op == "adopt" and key in self.suggestions:
                        g = self.suggestions[key]
                        suggestion = title(g, cats, msg, t)
                    else:
                        try:
                            validate(choice, self.n.models())
                            g = self.n.classify(msg, cats, t["name"], choice)
                            suggestion = title(g, cats, msg, t)
                        except Exception as exc:
                            return self._pause(op, ids, data, automatic, choice, exc)
                        if op == "adopt":
                            self.suggestions[key] = g
                    e["choice"] = choice
                    e["suggestion"] = suggestion
                    e.update(
                        target=suggestion["name"],
                        last=digest(msg),
                        changed=g.get("changed", True),
                    )
                if op == "name":
                    e["target"] = cloud.branch_name(t, clean(value))
                if op == "pin":
                    e["target"] = self.pin
                if op == "unpin":
                    if t["section"] != self.pin:
                        raise ValueError("未置顶")
                    e["target"] = (
                        t["original"] if t["original"] in self.groups else None
                    )
                    if t["original"] and not e["target"]:
                        e["note"] = "原分组已删除，将移到未分组"
                if op == "section":
                    if value is not None and value not in self.groups:
                        raise ValueError("分组不存在")
                    if self.pin and t["section"] == self.pin and value != self.pin:
                        e["note"] = (
                            "原分组 · "
                            + self.groups.get(t["original"], "未分组")
                            + "，移动后将同时取消置顶"
                        )
                    elif t["section"] != value:
                        e["note"] = "原分组 · " + self.groups.get(
                            t["section"], "未分组"
                        )
                if op == "archive":
                    if t["archive"]:
                        raise ValueError("已归档")
                    e["children"] = [
                        dict(id=x["id"], name=x["name"] or x["preview"])
                        for x in self.n.descendants(i)
                        if not x["archive"]
                    ]
                if op == "restore" and not t["archive"]:
                    raise ValueError("未归档")
                if op == "tag":
                    color = value["color"]
                    if not re.fullmatch("#[0-9a-fA-F]{6}", color):
                        raise ValueError("颜色格式错误")
                    e["target"] = {"name": clean(value["name"], 30), "color": color}
                if op == "undo":
                    with self.lock:
                        log = self.db.execute(
                            "select action,prev,post,undone from history where tid=? and seq=?",
                            (i, int(value)),
                        ).fetchone()
                    if (
                        not log
                        or log[3]
                        or log[0]
                        not in (
                            "ai",
                            "adopt",
                            "name",
                            "pin",
                            "section",
                            "unpin",
                            "auto",
                        )
                    ):
                        raise ValueError("此条记录不可撤销")
                    if json.loads(log[2]) != state(t):
                        raise ValueError("会话已变更，保留新状态")
                    e["undo"] = json.loads(log[1])
                    if e["undo"]["section"] and e["undo"]["section"] not in self.groups:
                        raise ValueError("原分组已删除")
            except Exception as err:
                e["error"] = str(err)[:200]
            data.append(e)
        return self.remember(op, data)

    def checkrow(self, e):
        i = e["id"]
        t = self.rows[i] if cloud.is_cloud(i) else self.merge(self.n.get(i))
        if state(t) != e["base"] or t["updated"] != e["updated"]:
            raise ValueError("预览后已变更，请重新预览")
        return t

    def apply(self, e, op, edit=None, selected=True):
        i = e["id"]
        t = self.checkrow(e)
        before = state(t)
        v = e["target"]
        a = t.copy()
        if cloud.is_cloud(i):
            if op in ("name", "ai"):
                if op == "ai" and t["locked"]:
                    raise ValueError("标题已锁定")
                manual = op == "name" or (edit is not None and edit != v)
                cloud.stage(self, a, clean(edit if edit is not None else v), manual)
            elif op in ("lock", "unlock"):
                a["locked"] = op == "lock"
                if a["locked"]:
                    a["draft"] = None
                self.save(a)
            elif op in ("tag", "untag"):
                a["tags"] = dict(a["tags"])
                if op == "tag":
                    a["tags"][v["name"]] = v["color"]
                else:
                    a["tags"].pop(v, None)
                self.save(a)
            else:
                raise ValueError("不支持此 ChatGPT 操作")
            return a
        if op in ("adopt", "ai", "auto"):
            if t["locked"]:
                raise ValueError("标题已锁定")
            if not selected:
                a.update(locked=True, managed=True)
            else:
                if t["busy"] or digest(self.n.messages(i)) != e["last"]:
                    raise ValueError("对话内容已变化，请重试")
                a.update(e["suggestion"])
                a["name"] = v
                a.update(managed=True, last=e["last"])
                if edit != None and edit != v:
                    a.update(name=cloud.branch_name(t, clean(edit)), locked=True)
                if (
                    op == "auto"
                    and not e["changed"]
                    and (structured_title(t["name"]) or e.get("duplicate"))
                ):
                    a["name"] = cloud.branch_name(t, t["name"])
        elif op == "name":
            a.update(name=clean(v), locked=True, managed=True)
        elif op in ("lock", "unlock"):
            a.update(locked=op == "lock", managed=True)
        elif op in ("section", "pin", "unpin"):
            if v and v not in self.groups:
                raise ValueError("目标分组已删除")
            if v == self.pin and self.pin:
                if t["section"] != self.pin:
                    a["original"] = t["section"]
            else:
                a["original"] = None
            a["section"] = v
        elif op in ("archive", "restore"):
            if op == "archive":
                children = {x["id"] for x in self.n.descendants(i) if not x["archive"]}
                if children != {x["id"] for x in e["children"]}:
                    raise ValueError("子会话范围有变，请重新预览")
            a["archive"] = op == "archive"
            if op == "restore" and not a["locked"]:
                a["managed"] = True
        elif op == "tag":
            a["tags"] = {**a["tags"], v["name"]: v["color"]}
        elif op == "untag":
            a["tags"] = {k: c for k, c in a["tags"].items() if k != v}
        elif op == "undo":
            a.update(e["undo"])
        else:
            raise ValueError("不支持的操作")
        for key in ("name", "section", "archive"):
            if a[key] != t[key]:
                if key == "name" and not a[key]:
                    a[key] = t["preview"] or "未命名会话"
                self.n.write(i, key, a[key])
                live = self.n.get(i)
                if live[key] != a[key]:
                    raise ValueError("原生状态未确认，请同步核对")
                a.update(live)
        self.save(a)
        if op == "undo":
            self.db.execute("update history set undone=1 where seq=?", (v,))
        if before != state(a):
            self.db.execute(
                "insert into history(at,tid,action,prev,post) values(?,?,?,?,?)",
                (now(), i, op, enc(before), enc(state(a))),
            )
        return a

    def commit(self, ticket, selected=None, edits=None, progress=lambda s: None):
        with self.lock:
            p = self.plans.pop(ticket, None)
            if not p or now() - p["time"] > 7200:
                raise ValueError("该预览已提交或已过期，请重新预览")
            op = p["op"]
            self.n.check()
            if op == "clear":
                self.opts["index"] = False
                self.setting("options", self.opts)
                self.db.execute("delete from body")
                for t in self.rows.values():
                    t["indexed"] = None
                    self.save(t)
                self.db.execute("vacuum")
                self.db.execute("pragma wal_checkpoint(truncate)")
                return dict(done=1, failed=[])
            self.sections()
        chosen = set(selected if selected != None else [e["id"] for e in p["entries"]])
        if op == "export":
            return self.export([e for e in p["entries"] if e["id"] in chosen])
        failed = []
        done = 0
        notes = []
        for j, e in enumerate(p["entries"], 1):
            i = e["id"]
            if i not in chosen and op != "adopt":
                continue
            progress(f"正在提交 {j} / {len(p['entries'])}")
            try:
                if e.get("error"):
                    raise ValueError(e["error"])
                with self.lock:
                    self.n.check()
                    self.apply(e, op, (edits or {}).get(i), i in chosen)
                    done += 1
                    if e.get("note") and op == "unpin":
                        notes.append(e["note"])
                    actual = {}
                    if e.get("children"):
                        try:
                            actual = {x["id"]: x for x in self.n.descendants(i)}
                        except Exception:
                            notes.append("请同步核对子会话归档范围")
                    for child in e.get("children", []):
                        k = child["id"]
                        if k in self.rows and k in actual:
                            self.merge(actual[k])
                        notes.append(
                            child["name"]
                            + (
                                " · 子会话已归档"
                                if actual.get(k, {}).get("archive")
                                else " · 子会话归档未确认"
                            )
                        )
            except Exception as err:
                failed.append(dict(name=e["name"], reason=str(err)[:200]))
        return dict(done=done, failed=failed, notes=notes)

    def export(self, entries):
        lines = []
        for e in entries:
            with self.lock:
                t = self.checkrow(e)
            lines.append("# " + (t["name"] or t["preview"]) + "\n")
            for role, s in self.n.messages(t["id"]):
                lines.append("## " + role + "\n\n" + s + "\n")
        return {"file": "会话记录.md", "text": "\n".join(lines)}

    def listing_csv(self, ids):
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["会话 ID", "标题", "项目", "类型", "更新时间", "标签", "已归档"])
        with self.lock:
            for i in ids:
                t = self.rows[i]
                w.writerow(
                    map(
                        safe_csv,
                        [
                            i,
                            t["name"] or t["preview"],
                            t["project"],
                            t["kind"],
                            stamp(t["updated"]),
                            "、".join(t["tags"]),
                            "是" if t["archive"] else "否",
                        ],
                    )
                )
        return {"file": "会话清单.csv", "text": "\ufeff" + out.getvalue()}

    def auto(self, i, retry=None):
        if cloud.is_cloud(i):
            return
        with self.lock:
            t = self.rows.get(i)
            if (
                self.paused is not retry
                or not self.opts["active"]
                or not t
                or not t["managed"]
                or t["locked"]
                or t["archive"]
                or t["busy"]
            ):
                return
            msgs = self.n.messages(i)
            if t["last"] == digest(msgs):
                return
            latest = next((s for r, s in reversed(msgs) if r == "用户"), "")
            if not latest or confirmation(latest):
                t["last"] = digest(msgs)
                self.save(t)
                return
        p = self.propose("ai", [i], automatic=True, retry=retry)
        if "paused" in p:
            if retry:
                return
            raise ValueError(p["paused"]["reason"])
        e = p["entries"][0]
        with self.lock:
            self.plans.pop(p["ticket"], None)
            if e.get("error"):
                raise ValueError(e["error"])
            self.n.check()
            if not self.opts["active"]:
                return
            if any(
                x["id"] != i and not x["archive"] and x["name"] == e["target"]
                for x in self.rows.values()
            ):
                e["changed"] = False
                e["duplicate"] = bool(t["name"])
            self.apply(e, "auto")
