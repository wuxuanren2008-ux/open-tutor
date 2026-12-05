"""游戏化状态：积分、连胜、等级、徽章、皮肤、每日任务。

对应 Sia /progress/sync 快照里的 points / streak / badges / equipped_skin /
today（证据：projects/reverse/asksia/ANALYSIS.md §3.3）。
所有状态落在 store 的 progress 表（key-value），data/ 内，关掉软件不丢。
纯本地实现，不接任何云端账号。
"""
import json
from datetime import date, timedelta

import store

# 徽章定义：id -> (名称, 说明, 图标)
BADGES = {
    "first_step": ("第一步", "完成第一次提问", "🌱"),
    "curious": ("好奇宝宝", "累计提 10 个问题", "🔍"),
    "streak3": ("三天连续", "连续学习 3 天", "🔥"),
    "streak7": ("一周坚持", "连续学习 7 天", "🏆"),
    "board_reader": ("板书达人", "看完一整块分步板书", "📋"),
    "quiz_ace": ("检查站满分", "在检查站一次答对", "✅"),
    "planner": ("备考规划师", "生成一份备考计划", "🗓️"),
    "card_maker": ("记忆收藏家", "拥有 10 张复习卡", "🃏"),
}

# 皮肤：对应 Sia 的 equipped_skin（桌宠外观）。用 CSS 主题色实现，无需图片资源。
SKINS = {
    "classic": ("经典紫", "#7c5cff"),
    "mint": ("薄荷绿", "#2ec4a6"),
    "sunset": ("日落橙", "#ff8a5b"),
    "ocean": ("海洋蓝", "#3a8dff"),
    "sakura": ("樱花粉", "#ff7eb6"),
}

DAILY_GOALS = [
    ("问 1 个问题", "questions", 1),
    ("读完 1 块板书", "board", 1),
    ("复习 3 张卡", "review", 3),
]

POINTS_PER_LEVEL = 120


def _load(key, default):
    raw = store.get_progress(key, None)
    if raw in (None, ""):
        return default
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return default


def _save(key, value):
    store.set_progress(key, json.dumps(value, ensure_ascii=False))


def _level(points):
    return int(points) // POINTS_PER_LEVEL + 1


def state():
    """完整快照，供首页 / 成长页渲染。"""
    points = int(_load("points", 0))
    return {
        "points": points,
        "level": _level(points),
        "next_level_points": POINTS_PER_LEVEL - (points % POINTS_PER_LEVEL),
        "streak": int(_load("streak_days", 0)),
        "longest_streak": int(_load("longest_streak", 0)),
        "badges": _load("badges", []),
        "skin": _load("skin", "classic"),
        "skins": [{"id": k, "name": v[0], "color": v[1]} for k, v in SKINS.items()],
        "badge_catalog": [{"id": k, "name": v[0], "desc": v[1], "icon": v[2]}
                          for k, v in BADGES.items()],
        "today": _today(),
        "checked_in": _load("last_checkin", "") == date.today().isoformat(),
    }


def _today():
    t = _load("today_progress", {})
    if t.get("date") != date.today().isoformat():
        t = {"date": date.today().isoformat(), "counts": {}}
    goals = []
    for label, key, target in DAILY_GOALS:
        done = int(t["counts"].get(key, 0))
        goals.append({"label": label, "done": min(done, target), "target": target})
    return goals


def bump_goal(key, amount=1):
    t = _today()
    # 重新取可写的 dict
    raw = _load("today_progress", {})
    if raw.get("date") != date.today().isoformat():
        raw = {"date": date.today().isoformat(), "counts": {}}
    counts = raw.setdefault("counts", {})
    counts[key] = int(counts.get(key, 0)) + amount
    _save("today_progress", raw)


def award(action, amount=None):
    """加积分并按需解锁徽章，返回 (新增积分, 本次解锁的徽章列表)。"""
    defaults = {"ask": 5, "board": 3, "quiz": 8, "checkin": 10,
                "plan": 6, "artifact": 4, "review": 2}
    pts = int(amount) if amount is not None else defaults.get(action, 1)
    points = int(_load("points", 0)) + pts
    _save("points", points)

    # 依据累计量解锁徽章
    unlocked = []
    have = set(_load("badges", []))

    def unlock(bid):
        if bid not in have:
            have.add(bid)
            unlocked.append({"id": bid, "name": BADGES[bid][0], "icon": BADGES[bid][2]})

    questions = int(store.get_progress("questions", "0") or 0)
    if questions >= 1:
        unlock("first_step")
    if questions >= 10:
        unlock("curious")
    if int(_load("streak_days", 0)) >= 3:
        unlock("streak3")
    if int(_load("streak_days", 0)) >= 7:
        unlock("streak7")
    if int(store.get_progress("board_reads", "0") or 0) >= 1:
        unlock("board_reader")
    if len(store.list_cards()) >= 10:
        unlock("card_maker")
    if action == "plan":
        unlock("planner")
    if action == "quiz":
        unlock("quiz_ace")
    _save("badges", sorted(have))
    return pts, unlocked


def checkin():
    """每日签到：连续天数 + 积分。同一天重复签到不累加。"""
    today = date.today()
    last = _load("last_checkin", "")
    if last == today.isoformat():
        return {"ok": False, "streak": int(_load("streak_days", 0)),
                "reason": "今天已经签到过啦"}
    if last:
        try:
            prev = date.fromisoformat(last)
            streak = int(_load("streak_days", 0)) + 1 if (today - prev).days == 1 else 1
        except ValueError:
            streak = 1
    else:
        streak = 1
    longest = max(int(_load("longest_streak", 0)), streak)
    _save("last_checkin", today.isoformat())
    _save("streak_days", streak)
    _save("longest_streak", longest)
    pts, unlocked = award("checkin")
    return {"ok": True, "streak": streak, "points": pts, "unlocked": unlocked}


def set_skin(skin_id):
    if skin_id not in SKINS:
        return {"ok": False, "reason": "未知皮肤"}
    _save("skin", skin_id)
    return {"ok": True, "skin": skin_id, "color": SKINS[skin_id][1]}
