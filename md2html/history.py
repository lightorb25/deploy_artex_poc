"""요약 이력 저장/조회.

생성된 각 요약을 /data/history 아래에 HTML/MD로 보관하고,
index.json에 목록(제목·대상·시각·심각도 집계)을 유지한다. 재기동에도 유지.
"""
import os
import re
import json
import time
import uuid
import threading

HISTORY_DIR = os.environ.get("HISTORY_DIR", "/data/history")
_lock = threading.Lock()
_ID_RE = re.compile(r"^[0-9A-Za-z\-]+$")


def _index_path():
    return os.path.join(HISTORY_DIR, "index.json")


def list_entries() -> list:
    try:
        with open(_index_path(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_entry(meta: dict, html_doc: str, md_doc: str, counts: dict) -> str:
    os.makedirs(HISTORY_DIR, exist_ok=True)
    eid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    with open(os.path.join(HISTORY_DIR, eid + ".html"), "w", encoding="utf-8") as f:
        f.write(html_doc)
    with open(os.path.join(HISTORY_DIR, eid + ".md"), "w", encoding="utf-8") as f:
        f.write(md_doc)
    entry = {
        "id": eid,
        "title": meta.get("title", ""),
        "target": meta.get("target", ""),
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "counts": counts,
    }
    with _lock:
        idx = list_entries()
        idx.insert(0, entry)
        with open(_index_path(), "w", encoding="utf-8") as f:
            json.dump(idx, f, ensure_ascii=False, indent=2)
    return eid


def get_doc(eid: str, ext: str):
    if not _ID_RE.match(eid) or ext not in ("html", "md"):
        return None
    p = os.path.join(HISTORY_DIR, eid + "." + ext)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return f.read()


def get_entry(eid: str):
    for e in list_entries():
        if e["id"] == eid:
            return e
    return None


def delete_entry(eid: str) -> bool:
    if not _ID_RE.match(eid):
        return False
    with _lock:
        idx = list_entries()
        new = [e for e in idx if e.get("id") != eid]
        if len(new) == len(idx):
            removed = False
        else:
            removed = True
            with open(_index_path(), "w", encoding="utf-8") as f:
                json.dump(new, f, ensure_ascii=False, indent=2)
    for ext in ("html", "md"):
        try:
            os.remove(os.path.join(HISTORY_DIR, eid + "." + ext))
        except OSError:
            pass
    return removed


def rename_entry(eid: str, title: str) -> bool:
    if not _ID_RE.match(eid):
        return False
    title = (title or "").strip()[:200]
    if not title:
        return False
    with _lock:
        idx = list_entries()
        found = False
        for e in idx:
            if e.get("id") == eid:
                e["title"] = title
                found = True
        if found:
            with open(_index_path(), "w", encoding="utf-8") as f:
                json.dump(idx, f, ensure_ascii=False, indent=2)
    return found
