"""ChatGPT metadata snapshot. No session credentials, transcript store or remote write API."""

import re
import time
import uuid

PREFIX = "chatgpt:"
FIELDS = {"id", "title", "project", "projectId", "section", "createdAt", "updatedAt"}
BRANCH = re.compile(r"^(?:(?:分支|Branch)\s*[·•]\s*)+", re.I)


def is_cloud(i):
    return isinstance(i, str) and i.startswith(PREFIX)


def branch_name(t, name):
    if t.get("branch") or BRANCH.match(t.get("name") or ""):
        tail = BRANCH.sub("", name.strip()).strip()
        if not tail:
            raise ValueError("请填写分支名称")
        return "分支 · " + tail
    return name


def metadata_messages(row):
    """Only the old title and project are ever provided to a ChatGPT title proposal."""
    return [
        [
            "用户",
            "仅依据原题和所属项目概括，不推断未提供的工作内容。原题为「"
            + BRANCH.sub("", row["name"])
            + "」，项目为「"
            + row["folder"]
            + "」。",
        ]
    ]


def text(value, limit):
    if not isinstance(value, str) or len(value) > limit or "\0" in value:
        raise ValueError("会话元数据无效")
    return value


def import_snapshot(e, items, groups, complete, total, owner):
    if owner != e.n.key:
        raise ValueError("账号已变化，停止同步")
    if complete is not True or not items or len(items) != total:
        raise ValueError("快照不完整，保留上次数据")
    e.n.check()
    with e.lock:
        e.sections()
        combined = {}
        branches = 0
        changed = 0
        conflicts = 0
        for item in items:
            if set(item) != FIELDS:
                raise ValueError("仅可导入 ChatGPT 标题与归属信息")
            uid = str(uuid.UUID(item["id"]))
            if uid != item["id"]:
                raise ValueError("无效的会话标识")
            i = PREFIX + uid
            if i in combined:
                raise ValueError("快照中存在重复会话")
            original = e.rows.get(i, {})
            title = text(item["title"], 2000)
            folder = text(item["project"], 240)
            section = text(item["section"] or "", 128)
            if section == "pinned":
                section = e.pin
            elif section and section not in groups:
                raise ValueError("未知分组")
            branch = bool(original.get("branch") or BRANCH.match(title))
            branches += branch
            locked = original.get("locked", False)
            managed = original.get("managed", False)
            draft = original.get("draft")
            if original and title != original["name"]:
                changed += 1
                if draft and draft["title"] == title:
                    locked = draft["manual"]
                else:
                    locked = True
                    conflicts += bool(draft)
                draft = None
                managed = True
            updated = int(item["updatedAt"])
            created = int(item["createdAt"])
            if not 0 <= updated < 32503680000 or not 0 <= created < 32503680000:
                raise ValueError("无效更新时间")
            combined[i] = dict(
                id=i,
                source="chatgpt",
                name=title,
                folder=folder,
                project=folder,
                projectId=text(item["projectId"] or "", 180),
                branch=branch,
                section=section or None,
                tags=original.get("tags", {}),
                original=None,
                kind="",
                updated=updated,
                created=created,
                busy=False,
                archive=False,
                parent=None,
                managed=managed,
                locked=locked,
                last="",
                indexed=None,
                preview="",
                summary="",
                draft=draft,
            )
        extra = {
            str(uuid.UUID(k)): text(v, 160)
            for k, v in groups.items()
            if k not in e.groups
        }
        stamp = int(time.time())
        old = {i for i in e.rows if is_cloud(i)}
        e.db.execute("BEGIN")
        try:
            e.db.executemany(
                "delete from rows where id=?", [(i,) for i in old - set(combined)]
            )
            import json

            e.db.executemany(
                "insert or replace into rows values(?,?)",
                [(i, json.dumps(t, ensure_ascii=False)) for i, t in combined.items()],
            )
            e.setting("chatgpt_synced", stamp)
            e.setting("chatgpt_groups", extra)
            e.db.execute("COMMIT")
        except Exception:
            e.db.execute("ROLLBACK")
            raise
        for i in old - set(combined):
            e.rows.pop(i, None)
        e.rows.update(combined)
        return dict(
            imported=total,
            branches=branches,
            changed=changed,
            conflicts=conflicts,
            projects=len({x["projectId"] for x in combined.values() if x["projectId"]}),
            removed=len(old - set(combined)),
        )


def stage(e, t, name, manual):
    if not is_cloud(t["id"]):
        raise ValueError("仅能暂存 ChatGPT 改名")
    name = branch_name(t, name.strip())
    if not name or len(name) > 120 or any(ord(c) < 32 for c in name):
        raise ValueError("请输入不超过 120 个字符的单行标题")
    t["draft"] = None if name == t["name"] else dict(title=name, manual=manual)
    e.save(t)


def drafts(e):
    with e.lock:
        return [
            dict(
                id=i[len(PREFIX) :],
                source="chatgpt",
                projectId=t["projectId"],
                old=t["name"],
                title=t["draft"]["title"],
                updatedAt=t["updated"],
            )
            for i, t in e.rows.items()
            if is_cloud(i) and t.get("draft")
        ]


def discard(e, ids):
    with e.lock:
        for i in ids:
            if not is_cloud(i) or i not in e.rows:
                raise ValueError("仅能撤回待提交的 ChatGPT 建议")
        for i in ids:
            t = e.rows[i]
            t["draft"] = None
            e.save(t)
        return dict(removed=len(ids))
