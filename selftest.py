"""自检：零网络、零密钥条件下验证全部核心逻辑。运行：python selftest.py"""
import os
import sys
import tempfile

# 用临时目录隔离测试数据
_TMP = tempfile.mkdtemp(prefix="opentutor-test-")
import store
store.DB_PATH = os.path.join(_TMP, "test.db")
import config
config.CONFIG_PATH = os.path.join(_TMP, "config.json")

import memory
import model_provider
import tutor

passed = 0
failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print("  [OK] " + name)
    else:
        failed += 1
        print("  [FAIL] " + name)


def section(t):
    print("\n== " + t + " ==")


def main():
    section("1. 离线导学引擎")
    off = model_provider.OfflineProvider()
    r = off.chat([{"role": "user", "content": "求 x^2+2x 的最小值"}])
    check("离线回复非空", bool(r))
    check("离线回复含引导步骤", "步骤" in r or "1." in r)
    check("离线不直接给答案的声明", "不直接给答案" in r)

    section("2. 配置与密钥脱敏")
    test_key = "sk-testkey1234567890"
    config.save_config({"provider": "openai", "base_url": "https://api.deepseek.com/v1",
                        "api_key": test_key, "model": "deepseek-chat"})
    cfg = config.get_config()
    check("配置写入读取", cfg["provider"] == "openai" and cfg["model"] == "deepseek-chat")
    pub = config.public_config()
    check("密钥脱敏", test_key not in pub["api_key"] and "*" in pub["api_key"])
    check("标记已设密钥", pub["api_key_set"] is True)
    os.environ["OPEN_TUTOR_API_KEY"] = "sk-envoverride"
    check("环境变量覆盖密钥", config.get_config()["api_key"] == "sk-envoverride")
    del os.environ["OPEN_TUTOR_API_KEY"]
    config.save_config({"provider": "offline"})

    section("3. 间隔复习算法")
    r1, i1 = memory.next_schedule(0, 5)
    check("首次答对间隔1天", (r1, i1) == (1, 1))
    r2, i2 = memory.next_schedule(1, 5)
    check("第二次答对间隔3天", (r2, i2) == (2, 3))
    r3, i3 = memory.next_schedule(2, 4)
    check("第三次答对间隔7天", (r3, i3) == (3, 7))
    rbad, ibad = memory.next_schedule(5, 1)
    check("答错回炉归零", (rbad, ibad) == (0, 0))
    check("到期判定-过去到期", memory.is_due("2020-01-01 00:00:00") is True)
    check("到期判定-未来未到期", memory.is_due("2099-01-01 00:00:00") is False)

    section("4. 存储层 CRUD")
    store.init()
    sid = store.create_session("测试会话", "MATH", "s-test001")
    check("建会话", sid == "s-test001")
    check("列会话", any(s["id"] == sid for s in store.list_sessions()))
    store.add_message(sid, "user", "问题1")
    store.add_message(sid, "assistant", "回答1")
    msgs = store.get_messages(sid)
    check("消息存取", len(msgs) == 2 and msgs[0]["role"] == "user")
    v = store.add_artifact(sid, "notes", "学习笔记", "内容A")
    v2 = store.add_artifact(sid, "notes", "学习笔记", "内容B")
    check("产物版本递增", v == 1 and v2 == 2)
    check("产物列表", len(store.list_artifacts(sid)) == 2)
    cid = store.add_card("什么是 p-value", "概率", "AP-STATS")
    check("建卡片", isinstance(cid, int))
    store.review_card(cid, 5, 1, 1, memory.due_date(1))
    cards = store.list_cards()
    check("复习卡更新", cards[0]["reps"] == 1 and cards[0]["interval"] == 1)
    store.bump_counter("questions", 3)
    check("进度计数", int(store.get_progress("questions")) == 3)

    section("5. 导学逻辑")
    # 回归：导学请求不得被误判成学习产物（提示词里含"解题过程/步骤"等普通词）
    normal = tutor.tutor_reply(model_provider.OfflineProvider(), [], "求 x^2 的最小值", "MATH")
    check("导学回复不是产物标题", "# 解题过程" not in normal and "# 学习笔记" not in normal)
    check("导学回复是引导步骤", "先说说" in normal and "1." in normal)
    board_test = tutor.board_steps(model_provider.OfflineProvider(), "求导得解", "题目")
    check("板书走独立分支", "【步骤1】" in board_test)
    msgs = tutor.build_messages([{"role": "user", "content": "旧问题"}], "新问题", "MATH")
    check("系统提示置顶", msgs[0]["role"] == "system" and "苏格拉底" in msgs[0]["content"])
    check("学科注入", any("MATH" in m.get("content", "") for m in msgs))
    check("历史与问题都在", msgs[-1]["content"] == "新问题" and any("旧问题" in m.get("content","") for m in msgs))
    board = "【步骤1】求导\n对 f(x) 求导得 f'(x)。\n\n【步骤2】解零点\n令 f'(x)=0。"
    steps = tutor.parse_board(board)
    check("白板步骤解析", len(steps) == 2 and steps[0]["title"] == "求导")
    fallback_steps = tutor.parse_board("普通文本没有标记")
    check("白板兜底解析", len(fallback_steps) >= 1)
    cards_text = "什么是 p-value | 原假设下的概率\nI型错误 | 弃真"
    parsed = tutor.parse_flashcards(cards_text)
    check("抽认卡解析", len(parsed) == 2 and parsed[0]["question"] == "什么是 p-value")

    section("6. Provider 工厂")
    check("offline 工厂", isinstance(model_provider.create_provider({"provider": "offline"}), model_provider.OfflineProvider))
    check("openai 工厂", isinstance(model_provider.create_provider({"provider": "openai"}), model_provider.OpenAICompatibleProvider))
    check("ollama 工厂", isinstance(model_provider.create_provider({"provider": "ollama"}), model_provider.OllamaProvider))
    ok1, _ = model_provider.test_provider({"provider": "offline"})
    check("离线自检通过", ok1 is True)

    section("7. 题库数据")
    import curriculum
    check("考试目录非空", len(curriculum.EXAMS) >= 10)
    check("示例题存在", len(curriculum.SAMPLE_QUESTIONS["MATH"]) >= 2)

    section("8. Sia 教学形态")
    import sia
    check("四阶段齐全", [s["id"] for s in sia.stage_meta()] == ["hint", "walk", "check", "quiz"])
    check("提示阶段不给答案措辞", "绝对不要给出答案" in sia.stage_system("hint"))
    check("桌宠台词按 cue", "陪你" in sia.pet_say("idle") or "随时" in sia.pet_say("idle"))
    check("未知 cue 回落", isinstance(sia.pet_say("不存在"), str) and sia.pet_say("不存在"))
    board_steps = [{"title": "求导", "body": "对函数求导"}, {"title": "解零点", "body": "令导数为零"}]
    tl = sia.board_timeline(board_steps)
    check("板书时间轴帧数", len(tl["frames"]) == 2)
    check("板书时间轴递增", tl["frames"][0]["t0"] < tl["frames"][1]["t0"])
    plan = sia.build_plan("SAT", "1400", 7, ["二次函数"])
    check("备考计划天数", len(plan["plan"]) == 7)
    check("薄弱点注入专项训练", "二次函数" in plan["plan"][2]["tasks"][0])
    check("薄弱点解析", "概率" in sia.parse_weak_points("二次函数、概率"))

    section("9. 游戏化")
    import game
    game._save("points", 0)
    game._save("badges", [])
    pts, unlocked = game.award("ask")
    check("积分累加", pts == 5 and game.state()["points"] == 5)
    check("等级推导", game.state()["level"] == 1)
    r1 = game.checkin()
    r2 = game.checkin()
    check("签到首次成功", r1["ok"] is True)
    check("单日重复签到被拦", r2["ok"] is False)
    check("皮肤切换", game.set_skin("mint")["ok"] is True and game.state()["skin"] == "mint")
    check("未知皮肤拒绝", game.set_skin("不存在")["ok"] is False)
    check("徽章解锁含第一步", any(b["id"] == "first_step" for b in unlocked)
          or "first_step" in game.state()["badges"])
    check("今日任务存在", len(game.state()["today"]) >= 2)

    section("10. 文稿解析")
    import documents, base64
    txt = base64.b64encode("第一讲 函数极限\n极限的定义".encode("utf-8")).decode()
    t, note = documents.parse_upload("讲义.txt", txt)
    check("txt 解析", "函数极限" in t and len(note) > 0)
    html_b64 = base64.b64encode("<html><body><h1>微积分</h1><p>导数入门</p><script>x=1</script></body></html>".encode()).decode()
    ht, _ = documents.parse_upload("a.html", html_b64)
    check("html 去标签", "微积分" in ht and "x=1" not in ht)
    gbk_b64 = base64.b64encode("中文内容".encode("gbk")).decode()
    gt, _ = documents.parse_upload("a.txt", gbk_b64)
    check("GBK 解码兜底", "中文内容" in gt)
    _, bad = documents.parse_upload("空.txt", "")
    check("空文件提示", "空" in bad)

    section("11. 额度账本")
    import quota
    quota.configure(name="测试套餐", total=100, unit="token")
    q = quota.state()
    check("额度配置", q["name"] == "测试套餐" and q["total"] == 100 and not q["unlimited"])
    ok1, q1 = quota.add_used(60)
    check("扣减额度", ok1 and q1["used"] == 60 and q1["remaining"] == 40)
    ok2, q2 = quota.add_used(50)
    check("超额拒绝", ok2 is False and q2["used"] == 60)
    q3 = quota.reset_used()
    check("重置已用", q3["used"] == 0 and q3["remaining"] == 100)
    quota.configure(total=0)
    check("不限额度", quota.state()["unlimited"] is True and quota.can_use(99999) is True)
    # provider 分类：离线/本地不扣，API 按 token 扣
    class FakeOffline: kind = "offline"; unit = "call"
    allowed, amt, _ = quota.charge_for_provider(FakeOffline())
    check("离线不扣费", allowed is True and amt == 0)
    quota.configure(total=1000, unit="token")
    class FakeAPI: kind = "openai"; unit = "token"
    allowed, amt, qs = quota.charge_for_provider(FakeAPI(), {"total_tokens": 30})
    check("API按token扣", allowed is True and amt == 30 and qs["used"] == 30)
    quota.configure(total=0)

    section("12. 课程与文稿存储")
    store.init()
    course_id = "c-selftest"
    store.create_course(course_id, "MATH", "测试课程", "cs-test")
    check("建课程", store.get_course(course_id)["title"] == "测试课程")
    did = store.add_document(course_id, "讲义.txt", "极限的定义与性质", 12)
    check("存文稿", store.get_document(did)["filename"] == "讲义.txt")
    check("列文稿", len(store.list_documents(course_id)) == 1)
    ctx = store.get_course_documents_text(course_id)
    check("文稿拼上下文", "极限" in ctx and "讲义.txt" in ctx)
    check("按科目筛课程", any(c["id"] == course_id for c in store.list_courses("MATH")))
    store.delete_course(course_id)
    check("删课程连带文稿", store.get_course(course_id) is None and len(store.list_documents(course_id)) == 0)

    section("13. 订阅账号直连")
    import subscriptions
    check("三种订阅 provider", set(config.SUBSCRIPTION_KINDS) ==
          set(subscriptions.SUBSCRIPTION_PROVIDERS.keys()))
    # 工厂按类型分发，不串参数
    cfg_sub = {"subscription": "chatgpt", "chatgpt_token": "tk_test", "claude_session": "sk_test",
               "gemini_cookies": "ck_test", "subscription_model": "", "subscription_base": ""}
    p = subscriptions.create_subscription("chatgpt", cfg_sub)
    check("ChatGPT 工厂", isinstance(p, subscriptions.ChatGPTSubscription) and p.access_token == "tk_test")
    pc = subscriptions.create_subscription("claude", cfg_sub)
    check("Claude 工厂", isinstance(pc, subscriptions.ClaudeSubscription) and pc.session_key == "sk_test")
    pg = subscriptions.create_subscription("gemini", cfg_sub)
    check("Gemini 工厂", isinstance(pg, subscriptions.GeminiSubscription) and pg.cookies == "ck_test")
    check("未知订阅回落 None", subscriptions.create_subscription("unknown", cfg_sub) is None)
    # 无凭据时给出可操作提示，不发网络请求
    check("无凭据提示", "未填写" in subscriptions.ChatGPTSubscription().chat([{"role": "user", "content": "hi"}]))
    # Gemini 嵌套回复解析
    sample = [["ix", "你好，我是 Gemini", None, None], ["x"]]
    check("Gemini 回复解析", subscriptions._find_reply(sample) == "你好，我是 Gemini")
    # provider 工厂：subscription 分支
    check("订阅分支工厂", isinstance(model_provider.create_provider(
        {"provider": "subscription", "subscription": "chatgpt", "chatgpt_token": "tk"}),
        subscriptions.ChatGPTSubscription))
    # 配置脱敏：订阅凭据不明文外泄
    fake_token = "x" * 32
    config.save_config({"provider": "subscription", "subscription": "chatgpt",
                        "chatgpt_token": fake_token})
    pub = config.public_config()
    check("订阅凭据脱敏", fake_token not in pub["chatgpt_token"] and pub["chatgpt_token_set"] is True)
    config.save_config({"provider": "offline"})

    section("14. 一键登录助手")
    import sub_login
    check("登录 URL 齐全", set(sub_login.LOGIN_URLS) == {"chatgpt", "claude", "gemini"})
    check("cookie 名非常量占位符", all("{{" not in c for c in
          sub_login.CHATGPT_COOKIES + sub_login.GOOGLE_COOKIES))
    check("未知任务状态", sub_login.status("no-such-token")["done"] is True)
    # 状态读写不崩（先建任务，_set 只更新已存在的任务）
    with sub_login._LOCK:
        sub_login._TASKS["tk1"] = {"status": "starting", "note": "", "kind": "chatgpt",
                                   "done": False, "success": False}
    sub_login._set("tk1", "waiting", "测试中")
    check("任务状态读写", sub_login.status("tk1")["status"] == "waiting")
    with sub_login._LOCK:
        sub_login._TASKS.pop("tk1", None)

    section("15. 文件夹批量导入")
    import base64 as _b64
    import importer

    # 文件名清洗：序号前缀要剥掉，正文保留
    check("剥 01_ 前缀", importer.clean_title("01_函数极限.txt") == "函数极限")
    check("剥 第1章 前缀", importer.clean_title("第1章 导数与微分.md") == "导数与微分")
    check("剥 第2讲 前缀", importer.clean_title("第2讲-不定积分.txt") == "不定积分")
    check("剥 1）前缀", importer.clean_title("1）概率初步.txt") == "概率初步")
    check("剥 一、前缀", importer.clean_title("一、集合论.txt") == "集合论")
    check("剥 Lesson 前缀", importer.clean_title("Lesson 3_Vectors.txt") == "Vectors")
    check("无前缀保留原名", importer.clean_title("线性代数入门.txt") == "线性代数入门")
    check("剥多层前缀", importer.clean_title("01_第1讲_极限.txt") == "极限")
    check("课标题带第N课", importer.lesson_title(3, "03_定积分.txt") == "第3课 · 定积分")

    # 后缀白名单
    check("txt 支持", importer.is_supported("a.txt"))
    check("docx 支持", importer.is_supported("a.DOCX"))
    check("png 不支持", not importer.is_supported("a.png"))
    check("无后缀不支持", not importer.is_supported("README"))

    # 自然排序：10 不能排在 2 前面
    names = ["10_c.txt", "2_b.txt", "1_a.txt"]
    ordered = sorted(names, key=importer.sort_key)
    check("自然排序 1<2<10", ordered == ["1_a.txt", "2_b.txt", "10_c.txt"])

    # 科目推断：请求未指定时取顶层文件夹名
    check("科目取顶层目录", importer._subject_of("高数/第1章.txt", "") == "高数")
    check("科目请求优先", importer._subject_of("高数/第1章.txt", "自定科目") == "自定科目")
    check("科目兜底", importer._subject_of("第1章.txt", "") == "导入课程")

    # 端到端：3 篇讲义 + 1 个不支持类型
    def _mk(name, body):
        return {"path": name, "content_b64": _b64.b64encode(body.encode("utf-8")).decode()}

    store.init()
    before_ids = {c["id"] for c in store.list_courses()}
    res = importer.import_folder([
        _mk("离散数学/03_图论.txt", "图的定义与欧拉回路"),
        _mk("离散数学/01_集合.txt", "集合的基本运算"),
        _mk("离散数学/02_关系.txt", "二元关系的性质"),
        _mk("离散数学/截图.png", "not a doc"),
    ], subject="")
    check("导入成功计数", res["ok"] is True and res["imported"] == 3)
    check("跳过不支持类型", res["skipped"] == 1)
    check("科目自动取文件夹名", res["subjects"] == ["离散数学"])
    check("按文件名序号建课", [c["title"] for c in res["courses"]] ==
          ["第1课 · 集合", "第2课 · 关系", "第3课 · 图论"])
    # 课程中心读出来的顺序必须是 1→2→3（不是 DESC 倒置）
    listed = [c for c in store.list_courses("离散数学") if c["id"] not in before_ids]
    check("列表顺序第1课在前", [c["title"] for c in listed] ==
          ["第1课 · 集合", "第2课 · 关系", "第3课 · 图论"])
    check("sort_order 递增", [c["sort_order"] for c in listed] == [1, 2, 3])
    # 每课文稿都注入了，能进导学
    check("每课有文稿", all(store.get_course_documents_text(c["id"]) for c in listed))
    check("文稿内容正确", "欧拉回路" in store.get_course_documents_text(listed[2]["id"]))
    check("导入可指定科目", importer.import_folder(
        [_mk("任意/01_一课.txt", "内容")], subject="自定科目")["subjects"] == ["自定科目"])
    check("空列表不报错", importer.import_folder([])["imported"] == 0)
    check("超量拒绝", importer.import_folder([{"path": "a.txt", "content_b64": ""}] * 301)["ok"] is False)
    # 清理导入的课程，保持后续用例干净
    for c in store.list_courses():
        if c["id"] not in before_ids:
            store.delete_course(c["id"])

    section("16. 课程排序（sort_order）")
    store.init()
    # 老库兼容：sort_order 列必须存在
    with store._conn() as _c:
        cols = [r["name"] for r in _c.execute("PRAGMA table_info(courses)")]
    check("courses 有 sort_order 列", "sort_order" in cols)
    base = {c["id"] for c in store.list_courses()}
    store.create_course("c-ord-a", "排序科目", "第1课 · A")
    store.create_course("c-ord-b", "排序科目", "第2课 · B")
    store.create_course("c-ord-c", "排序科目", "第3课 · C")
    ordered = [c["title"] for c in store.list_courses("排序科目")]
    check("新建课程按创建顺序", ordered == ["第1课 · A", "第2课 · B", "第3课 · C"])
    check("新建课程自动递增 sort_order",
          [c["sort_order"] for c in store.list_courses("排序科目")] == [1, 2, 3])
    store.create_course("c-ord-d", "排序科目", "第4课 · D", sort_order=4)
    check("显式指定 sort_order", store.get_course("c-ord-d")["sort_order"] == 4)
    for cid in ("c-ord-a", "c-ord-b", "c-ord-c", "c-ord-d"):
        store.delete_course(cid)
    check("清理后无残留", not store.list_courses("排序科目"))

    print("\n" + "=" * 40)
    print("结果: %d 通过 / %d 失败" % (passed, failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
