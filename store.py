"""SQLite 持久化：会话、消息、学习产物版本、复习卡、进度。"""
import os
import sqlite3
from datetime import datetime

import paths

DB_PATH = os.path.join(paths.data_dir(), "tutor.db")


def _conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY, title TEXT, subject TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT,
            content TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS artifacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, kind TEXT,
            title TEXT, content TEXT, version INTEGER, created_at TEXT);
        CREATE TABLE IF NOT EXISTS cards (
            id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT, answer TEXT,
            subject TEXT, reps INTEGER DEFAULT 0, interval INTEGER DEFAULT 0,
            due_at TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS progress (
            key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS courses (
            id TEXT PRIMARY KEY, subject TEXT, title TEXT,
            session_id TEXT, created_at TEXT, sort_order INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT, course_id TEXT,
            filename TEXT, content TEXT, size INTEGER, created_at TEXT);
        """)
        # 旧库兼容：courses 表可能是没有 sort_order 的版本，补一列（默认 0）
        cols = [r["name"] for r in c.execute("PRAGMA table_info(courses)")]
        if "sort_order" not in cols:
            c.execute("ALTER TABLE courses ADD COLUMN sort_order INTEGER DEFAULT 0")


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---- sessions ----
def create_session(title, subject, sid):
    with _conn() as c:
        c.execute("INSERT INTO sessions VALUES (?,?,?,?)", (sid, title, subject, _now()))
    return sid


def list_sessions():
    with _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM sessions ORDER BY created_at DESC")]


def delete_session(sid):
    with _conn() as c:
        for t in ("sessions", "messages", "artifacts"):
            c.execute("DELETE FROM %s WHERE session_id=?" % t, (sid,))


def add_message(sid, role, content):
    with _conn() as c:
        c.execute("INSERT INTO messages(session_id,role,content,created_at) VALUES (?,?,?,?)",
                  (sid, role, content, _now()))


def get_messages(sid):
    with _conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT role,content,created_at FROM messages WHERE session_id=? ORDER BY id", (sid,))]


# ---- artifacts ----
def add_artifact(sid, kind, title, content):
    with _conn() as c:
        row = c.execute("SELECT MAX(version) v FROM artifacts WHERE session_id=? AND title=?",
                        (sid, title)).fetchone()
        version = (row["v"] or 0) + 1
        c.execute("INSERT INTO artifacts(session_id,kind,title,content,version,created_at) VALUES (?,?,?,?,?,?)",
                  (sid, kind, title, content, version, _now()))
        return version


def list_artifacts(sid=None):
    with _conn() as c:
        if sid:
            return [dict(r) for r in c.execute(
                "SELECT * FROM artifacts WHERE session_id=? ORDER BY id DESC", (sid,))]
        return [dict(r) for r in c.execute("SELECT * FROM artifacts ORDER BY id DESC")]


# ---- review cards ----
def add_card(question, answer, subject):
    with _conn() as c:
        cur = c.execute("INSERT INTO cards(question,answer,subject,due_at,created_at) VALUES (?,?,?,?,?)",
                        (question, answer, subject, _now(), _now()))
        return cur.lastrowid


def list_cards(only_due=False):
    from memory import is_due
    with _conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM cards ORDER BY id")]
    if only_due:
        rows = [r for r in rows if is_due(r.get("due_at"))]
    return rows


def review_card(cid, quality, reps, interval, due_at):
    with _conn() as c:
        c.execute("UPDATE cards SET reps=?, interval=?, due_at=? WHERE id=?",
                  (reps, interval, due_at, cid))


def delete_card(cid):
    with _conn() as c:
        c.execute("DELETE FROM cards WHERE id=?", (cid,))


# ---- progress ----
def get_progress(key, default=None):
    with _conn() as c:
        row = c.execute("SELECT value FROM progress WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default


def set_progress(key, value):
    with _conn() as c:
        c.execute("INSERT INTO progress(key,value) VALUES (?,?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))


def bump_counter(key, amount=1):
    cur = int(get_progress(key, "0") or 0) + amount
    set_progress(key, cur)
    return cur


# ---- courses（科目下的课程）----
def create_course(cid, subject, title, session_id="", sort_order=None):
    """建课。sort_order 为 None 时取该科目当前最大值 +1，保证「按创建顺序从前往后」而不是倒序。"""
    with _conn() as c:
        if sort_order is None:
            row = c.execute("SELECT MAX(sort_order) m FROM courses WHERE subject=?", (subject,)).fetchone()
            sort_order = (row["m"] or 0) + 1
        c.execute("INSERT INTO courses(id,subject,title,session_id,created_at,sort_order) "
                  "VALUES (?,?,?,?,?,?)", (cid, subject, title, session_id, _now(), int(sort_order)))
    return cid


def list_courses(subject=None):
    """按 sort_order 升序（第1课→第2课…），同序时按创建时间升序兜底。"""
    with _conn() as c:
        if subject:
            rows = c.execute("SELECT * FROM courses WHERE subject=? "
                             "ORDER BY sort_order ASC, created_at ASC", (subject,))
        else:
            rows = c.execute("SELECT * FROM courses ORDER BY sort_order ASC, created_at ASC")
        return [dict(r) for r in rows]


def get_course(cid):
    with _conn() as c:
        row = c.execute("SELECT * FROM courses WHERE id=?", (cid,)).fetchone()
        return dict(row) if row else None


def update_course_session(cid, session_id):
    with _conn() as c:
        c.execute("UPDATE courses SET session_id=? WHERE id=?", (session_id, cid))


def delete_course(cid):
    with _conn() as c:
        c.execute("DELETE FROM documents WHERE course_id=?", (cid,))
        c.execute("DELETE FROM courses WHERE id=?", (cid,))


# ---- documents（课程文稿）----
def add_document(course_id, filename, content, size=0):
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO documents(course_id,filename,content,size,created_at) VALUES (?,?,?,?,?)",
            (course_id, filename, content, size, _now()))
        return cur.lastrowid


def list_documents(course_id):
    with _conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT id,filename,size,created_at,length(content) AS chars FROM documents "
            "WHERE course_id=? ORDER BY id", (course_id,))]


def get_document(doc_id):
    with _conn() as c:
        row = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        return dict(row) if row else None


def get_course_documents_text(course_id, limit=24000):
    """把一门课的所有文稿拼成上下文，供导学时注入；按总量截断，避免超出模型上下文。"""
    with _conn() as c:
        rows = c.execute("SELECT filename,content FROM documents WHERE course_id=? ORDER BY id",
                         (course_id,)).fetchall()
    parts, used = [], 0
    for r in rows:
        seg = "【文稿：%s】\n%s" % (r["filename"], r["content"] or "")
        if used + len(seg) > limit:
            seg = seg[:max(0, limit - used)]
            parts.append(seg)
            break
        parts.append(seg)
        used += len(seg)
    return "\n\n".join(parts)
