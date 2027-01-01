"""Model choices and validation for the title worker only."""

import re

DEFAULT = {"model": "gpt-6-luna", "effort": "low", "speed": "standard"}


class NamingUnavailable(RuntimeError):
    """The worker must wait for an explicit resume. Never retry against a different model."""


def catalog(models):
    result = []
    for m in models:
        slug = m.get("model", "")
        if m.get("hidden") or not re.fullmatch(
            r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,95}", slug
        ):
            continue
        efforts = [
            x["reasoningEffort"]
            for x in m.get("supportedReasoningEfforts", [])
            if x.get("reasoningEffort")
        ]
        speeds = []
        if m.get("defaultServiceTier") in (None, "standard", "default"):
            speeds.append("standard")
        if "fast" in (m.get("additionalSpeedTiers") or []) or any(
            x.get("id") == "priority" for x in m.get("serviceTiers") or []
        ):
            speeds.append("fast")
        if speeds and efforts:
            result.append(
                dict(
                    model=slug,
                    label=m.get("displayName") or slug,
                    efforts=efforts,
                    speeds=speeds,
                )
            )
    return sorted(result, key=lambda m: m["model"] != DEFAULT["model"])


def validate(choice, models):
    if not isinstance(choice, dict) or set(choice) != set(DEFAULT):
        raise NamingUnavailable("请检查智能整理的模型、推理强度与速度")
    current = next((m for m in models if m["model"] == choice["model"]), None)
    if not current:
        raise NamingUnavailable("所选模型不在当前账号的可用列表中")
    if (
        choice["effort"] not in current["efforts"]
        or choice["speed"] not in current["speeds"]
    ):
        raise NamingUnavailable("当前模型不支持所选推理强度或速度")
    return dict(choice)


def cli_options(choice):
    # Standard is the absence of a paid priority tier in a clean CLI configuration.
    args = [
        "--ignore-user-config",
        "--model",
        choice["model"],
        "--effort",
        choice["effort"],
    ]
    if choice["speed"] == "fast":
        args.extend(["--service-tier", "priority"])
    elif choice["speed"] != "standard":
        raise NamingUnavailable("无法确认速度档位")
    return args


def check_worker(stderr, choice):
    """Inspect only the CLI settings banner, never store worker output or user content."""
    lines = stderr.split("\n--------\n", 2)
    banner = lines[1] if len(lines) > 1 else stderr[:1000]
    for label, expected in (
        ("model", choice["model"]),
        ("reasoning effort", choice["effort"]),
    ):
        found = re.search(r"^" + label + r":\s*([^\s]+)", banner, re.M)
        if found and found[1] != expected:
            raise NamingUnavailable("CLI 回报的模型或推理强度与设置不一致，未采用结果")
    if "configured service tier" in stderr.lower() and "omitted" in stderr.lower():
        raise NamingUnavailable("Codex 未接受所选速度，未采用结果")
