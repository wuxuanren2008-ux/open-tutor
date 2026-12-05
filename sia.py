"""Sia 教学形态复刻：四阶段引导、桌宠台词、Live 板书时间轴、备考计划。

依据 projects/reverse/asksia/*.md 中已坐实的功能形态：
- 四阶段教学：提示→演练→检查站→测验（DEEP_DIVE.md §3）
- 桌宠 companion/narrator 状态机 + cue 台词（ANALYSIS.md §4）
- Live 白板按句揭示 + TTS 时间轴（ANALYSIS.md §4）：本地版无云端 TTS，
  改为按字数估算的打字机时间轴，纯前端播放。
- 备考：选考试→诊断→按天计划→预测分（DEEP_DIVE.md §3 Test-Prep）

未证实的上游模型/prompt/真实 TTS 不编造；模型调用走既有 model_provider。
"""
import re

# ---- 四阶段教学 ----
STAGES = [
    {"id": "hint", "name": "提示", "icon": "💡",
     "desc": "只指出卡住的那一步，不告诉你答案"},
    {"id": "walk", "name": "演练", "icon": "✏️",
     "desc": "一步一步推，关键处配图解"},
    {"id": "check", "name": "检查站", "icon": "🛑",
     "desc": "反过来考你一题，确认真的懂了"},
    {"id": "quiz", "name": "测验", "icon": "🧪",
     "desc": "几天后间隔复习，从薄弱点出题"},
]

STAGE_PROMPT = {
    "hint": ("现在是【提示】阶段。只点出学生卡住的那一步和用到的概念，"
             "用一两个引导性问题让他自己想，**绝对不要给出答案或完整步骤**。简短。"),
    "walk": ("现在是【演练】阶段。带学生一步一步推导，每步先让他想一想再给出该步，"
             "关键概念配一个简单例子。用 Markdown，公式用 $...$，可用序号步骤。"),
    "check": ("现在是【检查站】阶段。基于刚才的内容，出一道同类的小题反过来考学生，"
              "先只给题目，等学生作答。不要立刻给答案。"),
    "quiz": ("现在是【测验】阶段。出 2-3 道由浅入深的题检验掌握程度，"
             "每题留空让学生回答；最后才给简要点评。"),
}

# ---- 桌宠台词（companion 状态机，按 cue 取）----
PET_CUES = {
    "idle": ["今天学点什么？我在旁边陪你 😊", "有卡住的地方随时叫我～",
             "一小步一小步来，别急。"],
    "chat.intro": ["来，我们把问题拆开看看 🔍", "别急着要答案，先说说你怎么想的？"],
    "hint": ["我先给你一点点提示…", "想想这里用到了什么？"],
    "walk": ["好，我们一步步推 ✏️", "跟着我，每一步都想一下为什么。"],
    "check": ["轮到你啦，考考你 🛑", "这道题换你了，试试看。"],
    "quiz": ["检验一下成果 🧪", "这几题能过，就真的掌握了。"],
    "board": ["我把步骤写到白板上了 📋", "一块一块揭示，边看边想。"],
    "plan": ["计划排好了，每天一点就够 🗓️", "按节奏来，坚持比冲刺有用。"],
    "streak": ["连续学习，厉害！🔥", "保持住这个节奏！"],
    "done": ["漂亮，这题拿下了 ✅", "就是这样，逐步搞清楚最踏实。"],
    "offline": ["我现在是离线导学模式，也能陪你练。",
                "想让我更聪明，去设置里接你自己的 API 就行。"],
}
PET_MODES = {"companion": "陪学伙伴", "narrator": "讲解员"}


def pet_say(cue, seed=0):
    """按 cue 返回一句台词；seed 用于轮换，避免每句都一样。"""
    lines = PET_CUES.get(cue) or PET_CUES["idle"]
    return lines[abs(int(seed)) % len(lines)]


def stage_meta():
    return STAGES


def stage_system(stage):
    """返回该阶段注入的系统提示；未知阶段回落提示阶段。"""
    return STAGE_PROMPT.get(stage, STAGE_PROMPT["hint"])


# ---- Live 板书时间轴 ----
def board_timeline(steps, chars_per_second=14):
    """把白板步骤转成带开始时间的打字机时间轴（无云端 TTS 的本地替代）。

    每步 duration 由字数估算；前端按 t0 依次揭示、按 duration 打字机播放。
    """
    timeline = []
    t = 0.0
    for i, s in enumerate(steps):
        body = s.get("body", "")
        n = len(body)
        dur = max(1.5, round(n / chars_per_second, 1))
        timeline.append({
            "index": i,
            "title": s.get("title", "步骤 %d" % (i + 1)),
            "body": body,
            "t0": round(t, 1),
            "duration": dur,
        })
        t += dur + 0.5
    return {"frames": timeline, "total": round(t, 1)}


# ---- 备考计划（选考试 → 诊断 → 按天计划 → 预测分）----
PLAN_TEMPLATES = {
    "diagnostic": ["做 15 道诊断题，定位起点", "标记不确定知识点"],
    "daily": ["专项训练：薄弱知识点", "错题复盘：当天错当天讲", "口语/写出练习"],
    "mock": ["完整模考一套", "对答案并归类错题", "更新预测分"],
}


def build_plan(exam, target_score, days=7, weak_points=None):
    """生成按天计划（本地规则版，可解释、无外部依赖）。"""
    weak = weak_points or []
    out = []
    for d in range(1, days + 1):
        if d == 1:
            tasks = list(PLAN_TEMPLATES["diagnostic"])
        elif d == days:
            tasks = list(PLAN_TEMPLATES["mock"])
        else:
            tasks = list(PLAN_TEMPLATES["daily"])
            if weak:
                tasks[0] = "专项训练：" + "、".join(weak[:3])
        out.append({"day": d, "tasks": tasks})
    return {
        "exam": exam,
        "target": target_score,
        "days": days,
        "plan": out,
        "prediction": {"score": target_score, "band": "±60", "note": "预测分随每日练习更新"},
    }


def parse_weak_points(text):
    """从诊断/对话文本里抽出可能的薄弱知识点（按顿号/逗号/换行/分号）。"""
    if not text:
        return []
    parts = re.split(r"[、,，;；\n]+", text)
    return [p.strip() for p in parts if 1 < len(p.strip()) < 24][:8]
