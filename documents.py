"""文稿解析：把上传的讲义提取成纯文本，供课程导学注入上下文。

依赖策略：
- txt / md / json / csv / html / 代码：标准库直接解码（含 UTF-8/GBK 兜底）
- docx：python-docx（可选，缺失时给友好提示，不硬依赖）
- pdf：pypdf（可选，缺失时给友好提示）
前端把文件内容以 base64 传来，本模块负责解码与提取。
"""
import base64
import binascii
import html
import os
import re

MAX_CHARS = 200000  # 单篇文稿上限，防止撑爆上下文


def _decode_text(data):
    """字节 → 文本，UTF-8 优先，GBK 兜底。"""
    for enc in ("utf-8-sig", "utf-8", "gbk", "gb18030", "latin-1"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")


def _strip_html(text):
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return html.unescape(re.sub(r"[ \t]+", " ", text))


def parse_upload(filename, content_b64):
    """解析上传文件。返回 (文本, 提示信息)。文本为空表示解析失败。"""
    name = os.path.basename(filename or "").lower()
    try:
        data = base64.b64decode(content_b64 or "")
    except (binascii.Error, ValueError):
        return "", "文件解码失败，请重新上传"
    if not data:
        return "", "空文件"

    ext = os.path.splitext(name)[1]
    if ext in (".txt", ".md", ".markdown", ".json", ".csv", ".py", ".js", ".log", ".tex"):
        text = _decode_text(data)
    elif ext in (".html", ".htm", ".xml", ".svg"):
        text = _strip_html(_decode_text(data))
    elif ext == ".docx":
        try:
            import io
            import docx
            doc = docx.Document(io.BytesIO(data))
            parts = [p.text for p in doc.paragraphs]
            for table in doc.tables:
                for row in table.rows:
                    parts.append(" | ".join(cell.text for cell in row.cells))
            text = "\n".join(parts)
        except ImportError:
            return "", "Word(.docx) 解析需要 python-docx；可另存为 .txt 或 .md 后上传"
        except Exception as e:
            return "", "Word 解析失败：%s" % str(e)[:80]
    elif ext == ".pdf":
        try:
            import io
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            text = "\n".join((p.extract_text() or "") for p in reader.pages)
        except ImportError:
            return "", "PDF 解析需要 pypdf；可复制文字存为 .txt 或 .md 后上传"
        except Exception as e:
            return "", "PDF 解析失败：%s" % str(e)[:80]
    else:
        # 未知类型：尝试当文本读
        text = _decode_text(data)

    text = (text or "").strip()
    if not text:
        return "", "没能从文件里提取到文字（可能是扫描版图片），建议复制文字另存为 .txt"
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS]
        return text, "文稿较长，已截取前 %d 字" % MAX_CHARS
    return text, "已提取 %d 字" % len(text)
