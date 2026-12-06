"""本地订阅额度账本。

对应需求：用户填自己的订阅套餐（本地中转 / API 套餐）额度，软件按调用扣减，
首页能看剩余。离线导学与本地 Ollama 不消耗额度。
账本落在 store.progress，data/ 内，关掉软件不丢；不联任何云端计费。
"""
import json
from datetime import datetime

import store

# 扣费单位：token（按 usage.total_tokens）/ call（按调用次数）
UNITS = {"token": "Token", "call": "次"}
DEFAULT_PLAN = {
    "name": "我的套餐",
    "total": 0,          # 0 表示未设置额度（不限）
    "used": 0,
    "unit": "token",
    "note": "",
}


def _load():
    raw = store.get_progress("quota_plan", None)
    if not raw:
        return dict(DEFAULT_PLAN)
    try:
        p = json.loads(raw)
        base = dict(DEFAULT_PLAN)
        base.update(p)
        return base
    except (ValueError, TypeError):
        return dict(DEFAULT_PLAN)


def _save(plan):
    store.set_progress("quota_plan", json.dumps(plan, ensure_ascii=False))


def state():
    p = _load()
    total = int(p["total"] or 0)
    used = int(p["used"] or 0)
    return {
        "name": p["name"],
        "total": total,
        "used": used,
        "remaining": max(0, total - used) if total > 0 else -1,  # -1 = 不限
        "unit": p["unit"],
        "unit_label": UNITS.get(p["unit"], p["unit"]),
        "unlimited": total <= 0,
        "note": p.get("note", ""),
        "last_charge": store.get_progress("quota_last_charge", ""),
        "local_calls": int(store.get_progress("local_calls", "0") or 0),
        "percent": min(100, round(used / total * 100)) if total > 0 else 0,
    }


def configure(name=None, total=None, unit=None, note=None):
    p = _load()
    if name is not None:
        p["name"] = str(name)[:60]
    if total is not None:
        p["total"] = max(0, int(total))
    if unit in UNITS:
        p["unit"] = unit
    if note is not None:
        p["note"] = str(note)[:120]
    _save(p)
    return state()


def reset_used():
    p = _load()
    p["used"] = 0
    _save(p)
    return state()


def add_used(amount, log=True):
    """扣减额度。返回 (是否允许调用, 状态)。总额度为 0 表示不限，始终允许。"""
    p = _load()
    total = int(p["total"] or 0)
    amount = max(0, int(amount or 0))
    if total > 0 and int(p["used"]) + amount > total:
        return False, state()
    p["used"] = int(p["used"]) + amount
    _save(p)
    if log:
        store.set_progress("quota_last_charge", "%s | -%d %s | %s" % (
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"), amount,
            UNITS.get(p["unit"], p["unit"]), p["name"]))
    return True, state()


def can_use(amount=1):
    p = _load()
    total = int(p["total"] or 0)
    if total <= 0:
        return True
    return int(p["used"]) + max(0, int(amount)) <= total


def charge_for_provider(provider, usage=None):
    """按 provider 类型决定扣减：
    - openai（自己填 key 的 API / 中转）：按 usage token 扣本地账本
    - subscription（复用会员额度）：会员额度在订阅方，本地只记次数，不扣账本
    - offline / ollama：不扣

    返回 (是否允许, 扣减量, 状态)。
    """
    kind = getattr(provider, "kind", "offline")
    if kind != "openai":
        # 订阅/离线/本地：记一次调用，不扣本地额度
        store.bump_counter("local_calls", 1)
        return True, 0, state()
    amount = 1
    if getattr(provider, "unit", "token") == "token" and isinstance(usage, dict):
        amount = int(usage.get("total_tokens") or 0) or 1
    allowed, st = add_used(amount)
    return allowed, amount, st
