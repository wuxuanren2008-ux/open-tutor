"""OpenTutor 本地服务：标准库 http.server，零第三方依赖。"""
import json
import os
import sys
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import config
import curriculum
import documents
import game
import importer
import memory
import model_provider
import paths
import quota
import sia
import store
import sub_login
import tutor

STATIC = paths.static_dir()
HOST = os.environ.get("OPEN_TUTOR_HOST", "127.0.0.1")
PORT = int(os.environ.get("OPEN_TUTOR_PORT", "8766"))


def provider():
    return model_provider.create_provider(config.get_config())


def ok(handler, data, code=200):
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type")
    handler.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass  # 静默日志，避免泄露查询内容

    def do_OPTIONS(self):
        ok(self, {})

    def _body(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            return json.loads(self.rfile.read(length) or "{}")
        except (ValueError, json.JSONDecodeError):
            return {}

    def do_GET(self):
        parsed = urlparse(self.path)
        path, q = parsed.path, parse_qs(parsed.query)
        if path == "/" or path == "/index.html":
            return self._static("index.html")
        if path.startswith("/static/"):
            return self._static(path[len("/static/"):])
        if path == "/api/meta":
            return ok(self, {
                "subjects": curriculum.SUBJECTS,
                "exams": curriculum.EXAMS,
                "config": config.public_config(),
                "progress": {
                    "messages": int(store.get_progress("messages", "0")),
                    "questions": int(store.get_progress("questions", "0")),
                    "streak": int(store.get_progress("streak", "0")),
                },
                "game": game.state(),
                "quota": quota.state(),
                "subscription": config.get_config().get("subscription", "chatgpt"),
                "stages": sia.stage_meta(),
            })
        if path == "/api/game":
            return ok(self, game.state())
        if path == "/api/quota":
            return ok(self, quota.state())
        if path == "/api/sub/login/status":
            token = q.get("token", [""])[0]
            return ok(self, sub_login.status(token))
        if path == "/api/academy":
            # 科目 → 课程树，附每门课的文稿数与最近文稿；课程按 sort_order 升序（第1课→第N课）
            subjects = {}
            for c in store.list_courses():
                key = c["subject"] or "未分科"
                docs = store.list_documents(c["id"])
                subjects.setdefault(key, []).append({
                    "id": c["id"], "title": c["title"], "session_id": c["session_id"],
                    "created_at": c["created_at"], "sort_order": c.get("sort_order", 0),
                    "doc_count": len(docs),
                    "docs": [{"id": d["id"], "filename": d["filename"], "chars": d["chars"]} for d in docs]})
            return ok(self, {"subjects": [{"name": k, "courses": v} for k, v in subjects.items()]})
        if path == "/api/course":
            cid = q.get("id", [""])[0]
            course = store.get_course(cid)
            if not course:
                return ok(self, {"error": "课程不存在"}, 404)
            return ok(self, {"course": course, "documents": store.list_documents(cid),
                             "messages": store.get_messages(course["session_id"]) if course["session_id"] else []})
        if path == "/api/pet":
            cue = q.get("cue", ["idle"])[0]
            seed = int(q.get("seed", ["0"])[0] or 0)
            return ok(self, {"text": sia.pet_say(cue, seed)})
        if path == "/api/sessions":
            return ok(self, store.list_sessions())
        if path == "/api/messages":
            return ok(self, store.get_messages(q.get("sid", [""])[0]))
        if path == "/api/artifacts":
            return ok(self, store.list_artifacts(q.get("sid", [""])[0] or None))
        if path == "/api/cards":
            return ok(self, store.list_cards(only_due=q.get("due", ["0"])[0] == "1"))
        return ok(self, {"error": "not found"}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        b = self._body()

        if path == "/api/config":
            cfg = config.save_config(b)
            result, note = model_provider.test_provider(cfg)
            return ok(self, {"config": config.public_config(), "ok": result, "note": note})

        if path == "/api/test-model":
            result, note = model_provider.test_provider(config.get_config())
            return ok(self, {"ok": result, "note": note})

        if path == "/api/session/new":
            sid = "s-" + uuid.uuid4().hex[:10]
            store.create_session(b.get("title", "新会话"), b.get("subject", ""), sid)
            return ok(self, {"sid": sid})

        if path == "/api/session/delete":
            store.delete_session(b.get("sid", ""))
            return ok(self, {"ok": True})

        if path == "/api/chat":
            sid = b.get("sid", "")
            question = b.get("question", "").strip()
            if not sid or not question:
                return ok(self, {"error": "缺少 sid 或 question"}, 400)
            hist = store.get_messages(sid)
            subject = b.get("subject", "")
            reply = tutor.tutor_reply(provider(), hist, question, subject)
            store.add_message(sid, "user", question)
            store.add_message(sid, "assistant", reply)
            store.bump_counter("messages", 2)
            store.bump_counter("questions", 1)
            # 白板分步
            steps = tutor.parse_board(tutor.board_steps(provider(), reply, question))
            return ok(self, {"reply": reply, "steps": steps})

        if path == "/api/board":
            answer = b.get("answer", "")
            question = b.get("question", "")
            steps = tutor.parse_board(tutor.board_steps(provider(), answer, question))
            return ok(self, {"steps": steps})

        if path == "/api/artifact":
            sid = b.get("sid", "")
            kind = b.get("kind", "notes")
            hist = store.get_messages(sid)
            content = tutor.make_artifact(provider(), kind, hist)
            title = {"notes": "学习笔记", "solution": "解题过程", "flashcards": "抽认卡"}.get(kind, kind)
            version = store.add_artifact(sid, kind, title, content)
            if kind == "flashcards":
                for c in tutor.parse_flashcards(content):
                    store.add_card(c["question"], c["answer"], b.get("subject", ""))
            return ok(self, {"content": content, "version": version})

        if path == "/api/card/new":
            cid = store.add_card(b.get("question", ""), b.get("answer", ""), b.get("subject", ""))
            return ok(self, {"id": cid})

        if path == "/api/card/review":
            card_id = int(b.get("id", 0))
            quality = int(b.get("quality", 3))
            cards = {c["id"]: c for c in store.list_cards()}
            card = cards.get(card_id)
            if not card:
                return ok(self, {"error": "卡片不存在"}, 404)
            reps, interval = memory.next_schedule(card["reps"], quality)
            due = memory.due_date(interval)
            store.review_card(card_id, quality, reps, interval, due)
            return ok(self, {"reps": reps, "interval": interval, "due_at": due})

        if path == "/api/card/delete":
            store.delete_card(int(b.get("id", 0)))
            return ok(self, {"ok": True})

        if path == "/api/question/bank":
            code = b.get("code", "MATH")
            return ok(self, curriculum.SAMPLE_QUESTIONS.get(code, []))

        if path == "/api/streak":
            v = store.bump_counter("streak", 1)
            return ok(self, {"streak": v})

        # ---- 科目 / 课程 / 文稿 ----
        if path == "/api/course/new":
            import uuid as _uuid
            cid = "c-" + _uuid.uuid4().hex[:10]
            subject = b.get("subject", "").strip() or "未分科"
            title = b.get("title", "").strip() or "新课程"
            store.create_course(cid, subject, title)
            return ok(self, {"id": cid, "subject": subject, "title": title})

        if path == "/api/course/delete":
            store.delete_course(b.get("id", ""))
            return ok(self, {"ok": True})

        if path == "/api/course/import":
            # 文件夹批量导入：每篇文档 → 一门课，标题「第N课 · XXX」，按 N 升序展示
            result = importer.import_folder(b.get("files") or [], (b.get("subject") or "").strip())
            return ok(self, result, 200 if result.get("ok") else 400)

        if path == "/api/document/upload":
            cid = b.get("course_id", "")
            name = b.get("filename", "")
            if not store.get_course(cid):
                return ok(self, {"error": "课程不存在"}, 404)
            text, note = documents.parse_upload(name, b.get("content_b64", ""))
            if not text:
                return ok(self, {"error": note or "解析失败"}, 400)
            doc_id = store.add_document(cid, name, text, len(text))
            return ok(self, {"id": doc_id, "chars": len(text), "note": note})

        if path == "/api/document/delete":
            doc_id = int(b.get("id", 0))
            with store._conn() as c:
                c.execute("DELETE FROM documents WHERE id=?", (doc_id,))
            return ok(self, {"ok": True})

        # ---- 一键登录（弹窗登录自动回填凭据）----
        if path == "/api/sub/login/start":
            kind = b.get("kind", "chatgpt")
            token = sub_login.new_task(kind)
            return ok(self, {"token": token})

        # ---- 本地订阅额度 ----
        if path == "/api/quota/config":
            return ok(self, quota.configure(
                name=b.get("name"), total=b.get("total"), unit=b.get("unit"), note=b.get("note")))
        if path == "/api/quota/reset":
            return ok(self, quota.reset_used())

        # ---- 课程导学：注入该课文稿 + 按额度扣减 ----
        if path == "/api/course/chat":
            cid = b.get("course_id", "")
            course = store.get_course(cid)
            if not course:
                return ok(self, {"error": "课程不存在"}, 404)
            question = b.get("question", "").strip()
            if not question:
                return ok(self, {"error": "缺少问题"}, 400)
            p = provider()
            # 只有自己填 key 的 API 才受本地账本额度限制；订阅/离线/本地不拦
            if getattr(p, "kind", "offline") == "openai" and not quota.can_use(1):
                return ok(self, {"error": "本地 API 额度已用完，请到设置里调整或重置", "quota": quota.state()}, 402)
            sid = course["session_id"]
            if not sid:
                import uuid as _uuid
                sid = "cs-" + _uuid.uuid4().hex[:10]
                store.update_course_session(cid, sid)
            hist = store.get_messages(sid)
            subject = course["subject"]
            ctx = store.get_course_documents_text(cid)
            msgs = [{"role": "system", "content": sia.stage_system(b.get("stage", "hint"))}]
            if subject:
                msgs.append({"role": "system", "content": "当前课程：%s（%s）" % (course["title"], subject)})
            if ctx:
                msgs.append({"role": "system", "content":
                    "以下是本课讲义，回答时优先依据它；讲义没覆盖的再结合常识，并说明是补充：\n" + ctx})
            for item in hist:
                if item.get("role") in ("user", "assistant"):
                    msgs.append({"role": item["role"], "content": item.get("content", "")})
            msgs.append({"role": "user", "content": question})
            reply = p.chat(msgs)
            charged, charge_amount, qstate = quota.charge_for_provider(p, getattr(p, "last_usage", None))
            store.add_message(sid, "user", question)
            store.add_message(sid, "assistant", reply)
            store.bump_counter("messages", 2)
            store.bump_counter("questions", 1)
            game.award("ask")
            return ok(self, {"reply": reply, "quota": qstate, "charged": charged,
                             "games": game.state()})

        # ---- Sia 形态端点 ----
        if path == "/api/stage/chat":
            # 四阶段引导：把该阶段的系统提示注入导学请求
            sid = b.get("sid", "")
            question = b.get("question", "").strip()
            stage = b.get("stage", "hint")
            if not sid or not question:
                return ok(self, {"error": "缺少 sid 或 question"}, 400)
            hist = store.get_messages(sid)
            subject = b.get("subject", "")
            system = sia.stage_system(stage)
            msgs = [{"role": "system", "content": system}]
            if subject:
                msgs.append({"role": "system", "content": "当前学科：%s" % subject})
            for item in hist:
                if item.get("role") in ("user", "assistant"):
                    msgs.append({"role": item["role"], "content": item.get("content", "")})
            msgs.append({"role": "user", "content": question})
            reply = provider().chat(msgs)
            store.add_message(sid, "user", question)
            store.add_message(sid, "assistant", reply)
            store.bump_counter("messages", 2)
            store.bump_counter("questions", 1)
            pts, unlocked = game.award("ask")
            game.bump_goal("questions", 1)
            return ok(self, {"reply": reply, "stage": stage, "cue": stage,
                             "points": pts, "unlocked": unlocked,
                             "game": game.state()})

        if path == "/api/live/timeline":
            steps = b.get("steps")
            if not isinstance(steps, list) or not steps:
                question = b.get("question", "")
                answer = b.get("answer", "")
                steps = tutor.parse_board(tutor.board_steps(provider(), answer, question))
            tl = sia.board_timeline(steps)
            store.bump_counter("board_reads", 1)
            game.bump_goal("board", 1)
            game.award("board")
            return ok(self, tl)

        if path == "/api/plan":
            exam = b.get("exam", "SAT")
            target = b.get("target", "")
            days = int(b.get("days", 7) or 7)
            weak = sia.parse_weak_points(b.get("weak", ""))
            plan = sia.build_plan(exam, target, days, weak)
            game.award("plan")
            return ok(self, plan)

        if path == "/api/game/checkin":
            return ok(self, game.checkin())

        if path == "/api/game/skin":
            return ok(self, game.set_skin(b.get("skin", "classic")))

        if path == "/api/game/bump":
            action = b.get("action", "")
            pts, unlocked = game.award(action, b.get("amount"))
            return ok(self, {"points": pts, "unlocked": unlocked, "game": game.state()})

        return ok(self, {"error": "not found"}, 404)

    def _static(self, name):
        # 只允许访问 static 目录内的文件，防目录穿越
        name = os.path.basename(name)
        full = os.path.join(STATIC, name)
        if not os.path.isfile(full):
            full = os.path.join(STATIC, "index.html")
        ext = os.path.splitext(full)[1]
        ctype = {".html": "text/html", ".js": "application/javascript",
                 ".css": "text/css", ".png": "image/png", ".svg": "image/svg+xml"}.get(ext, "text/plain")
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def pick_server(start_port):
    """端口被占用时自动往后找一个可用端口，最多试 20 个。"""
    last = None
    for p in range(start_port, start_port + 20):
        try:
            return ThreadingHTTPServer((HOST, p), Handler), p
        except OSError as e:
            last = e
    raise SystemExit("端口 %d-%d 都被占用，请设 OPEN_TUTOR_PORT 指定其它端口。" %
                     (start_port, start_port + 19))


def main():
    store.init()
    srv, port = pick_server(PORT)
    url = "http://%s:%d/" % (HOST if HOST != "0.0.0.0" else "127.0.0.1", port)
    print("OpenTutor running at " + url, flush=True)
    print("Provider:", config.get_config()["provider"], flush=True)
    if port != PORT:
        print("端口 %d 被占用，已自动改用 %d。" % (PORT, port), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped.")


if __name__ == "__main__":
    main()
