"""文件夹批量导入：把一个文件夹里的讲义逐个识别成一门课，并按第1课→第N课排序。

零第三方依赖，只用标准库 + 项目内的 documents / store。

设计要点：
- 前端用 <input type="file" webkitdirectory> 选文件夹，浏览器拿不到绝对路径，
  所以由前端读成 base64 逐个传来，后端只做解析与入库（别人克隆也能用）。
- 科目名：请求指定 > 所选文件夹顶层目录名 > 「导入课程」。
- 课标题：去掉扩展名与开头序号后加「第N课 · 」前缀。
- 排序：courses.sort_order = N，list_courses 按它升序返回。
"""
import os
import re
import uuid

import documents
import store

# 支持导入的后缀（与 documents.parse_upload 的能力对齐）
SUPPORTED_EXT = (".txt", ".md", ".markdown", ".json", ".csv",
                 ".html", ".htm", ".xml", ".docx", ".pdf")

DEFAULT_SUBJECT = "导入课程"
# 单次导入上限，防止一次塞几千个文件把内存和数据库撑爆
MAX_FILES = 300

# 开头序号的各种写法：01_ / 01. / 01- / 第1章 / 第一讲 / 第 3 节 / 1） / (1) / 一、
_CN_NUM = "一二三四五六七八九十百零〇两"
_PREFIX_PATTERNS = [
    re.compile(r"^\s*第\s*[0-9%s]+\s*[章节讲课回部篇单元]\s*[·\-_.、:：\s]*" % _CN_NUM),
    re.compile(r"^\s*[（(]\s*[0-9%s]+\s*[)）]\s*" % _CN_NUM),
    re.compile(r"^\s*[0-9]{1,3}\s*[）)]\s*"),
    re.compile(r"^\s*[0-9]{1,3}\s*[·\-_.、:：]\s*"),
    re.compile(r"^\s*[0-9]{1,3}\s+(?=[^\s])"),
    re.compile(r"^\s*[%s]+\s*[、.．]\s*" % _CN_NUM),
    re.compile(r"^\s*(lesson|chapter|unit|lecture|week)\s*[0-9]{1,3}\s*[·\-_.、:：]?\s*", re.I),
    re.compile(r"^\s*[·\-_.、:：]+\s*"),
]


def is_supported(filename):
    return os.path.splitext(filename or "")[1].lower() in SUPPORTED_EXT


def clean_title(filename):
    """文件名 → 干净课程名：去目录、去扩展名、去开头序号。"""
    name = (filename or "").replace("\\", "/").split("/")[-1]
    stem, _ext = os.path.splitext(name)
    title = stem.strip()
    # 序号可能叠两层（如「01_第1讲_函数」），最多剥 3 次
    for _ in range(3):
        before = title
        for pat in _PREFIX_PATTERNS:
            title = pat.sub("", title, count=1)
        title = title.strip(" _·-、:：")
        if title == before:
            break
    return title or stem.strip() or "未命名课程"


def lesson_title(index, filename):
    """第 N 课的展示标题。"""
    return "第%d课 · %s" % (index, clean_title(filename))


def sort_key(path):
    """文件夹内的自然排序：数字段按数值比较，避免 10 排在 2 前面。"""
    parts = re.split(r"(\d+)", (path or "").lower())
    return [(0, int(p)) if p.isdigit() else (1, p) for p in parts if p != ""]


def _subject_of(path, fallback_subject):
    """从 webkitRelativePath 取顶层文件夹名作为科目名。"""
    if fallback_subject:
        return fallback_subject
    p = (path or "").replace("\\", "/")
    top = p.split("/")[0] if "/" in p else ""
    return (top or "").strip() or DEFAULT_SUBJECT


def import_folder(files, subject=""):
    """批量导入。files: [{"path"/"name": str, "content_b64": str}, ...]

    返回 {"ok":True,"imported":N,"skipped":N,"courses":[{id,title,subject,chars,source}],
          "skipped_files":[{name,reason}], "subjects":[...]}
    """
    files = files or []
    if not isinstance(files, list):
        return {"ok": False, "error": "files 必须是数组"}
    if len(files) > MAX_FILES:
        return {"ok": False, "error": "一次最多导入 %d 个文件，请分文件夹导入" % MAX_FILES}

    # 1) 过滤 + 按路径自然排序，保证「第1课」是文件里排序最靠前的那篇
    accepted, skipped = [], []
    for f in files:
        if not isinstance(f, dict):
            skipped.append({"name": "?", "reason": "格式无效"})
            continue
        path = f.get("path") or f.get("name") or ""
        if not path:
            skipped.append({"name": "?", "reason": "缺少文件名"})
            continue
        if not is_supported(path):
            skipped.append({"name": path, "reason": "不支持的类型"})
            continue
        accepted.append(f)
    accepted.sort(key=lambda f: sort_key(f.get("path") or f.get("name") or ""))

    # 2) 逐篇解析 → 每篇建一门课
    created = []
    index = 0
    for f in accepted:
        path = f.get("path") or f.get("name") or ""
        text, note = documents.parse_upload(path, f.get("content_b64", ""))
        if not text:
            skipped.append({"name": path, "reason": note or "解析失败"})
            continue
        index += 1
        subj = _subject_of(path, subject)
        title = lesson_title(index, path)
        cid = "c-" + uuid.uuid4().hex[:10]
        store.create_course(cid, subj, title, "", sort_order=index)
        store.add_document(cid, path.replace("\\", "/").split("/")[-1], text, len(text))
        created.append({"id": cid, "title": title, "subject": subj,
                        "chars": len(text), "source": path, "note": note})

    return {
        "ok": True,
        "imported": len(created),
        "skipped": len(skipped),
        "courses": created,
        "skipped_files": skipped[:50],
        "subjects": sorted({c["subject"] for c in created}),
    }
