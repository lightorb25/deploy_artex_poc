#!/usr/bin/env python3
"""ARTEX 리포트(.md) → 한국어 변환기 (core).

원칙: "원문 md는 코드가 그대로 보존하고, 영어 문장만 골라서 그 자리만 바꿔 끼운다."
  - LLM에게 문서를 다시 쓰게 하지 않는다 → 문단·섹션·코드 누락이 구조적으로 불가능.
  - 코드블록, 표 구분선, 이미 한국어인 줄은 손대지 않는다(바이트 단위 그대로).
  - 영어 비중이 높은 줄(또는 표 셀)만 추출해 LLM에 일괄 번역 요청.
    인라인 코드(`...`)와 URL은 자리표시자로 보호하고, 검증 실패 시 원문 유지.
  - 반복되는 ARTEX 섹션명/라벨은 사전으로 결정적 번역(LLM 호출 없음).
  - 상단 통계(전체/심각/높음/보통 …)는 원문 헤더에서 직접 집계.
"""
import os
import re
import json
import time
import html
import argparse

import requests

RETRY_ATTEMPTS = int(os.environ.get("LLM_RETRY", "3"))
BATCH_CHARS = int(os.environ.get("LLM_BATCH_CHARS", "2500"))
BATCH_ITEMS = int(os.environ.get("LLM_BATCH_ITEMS", "25"))

SEV_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}
SEV_KO = {"CRITICAL": "심각", "HIGH": "높음", "MEDIUM": "보통", "LOW": "낮음", "INFO": "정보"}
SEV_COLOR = {"CRITICAL": "#A32D2D", "HIGH": "#C0432A", "MEDIUM": "#B07B14",
             "LOW": "#185FA5", "INFO": "#5F5E5A"}

FINDING_RE = re.compile(r"^###\s+(\d+)\.\s*\[([A-Za-z]+)\]\s*(.+?)\s*$", re.M)


def _env_cfg() -> dict:
    return {
        "base_url": os.environ.get("OPENAI_BASE_URL", "http://host.docker.internal:8000/v1").rstrip("/"),
        "api_key": os.environ.get("OPENAI_API_KEY", "EMPTY"),
        "model": os.environ.get("OPENAI_MODEL", "qwen3-30b-a3b"),
        "timeout": int(os.environ.get("LLM_TIMEOUT", "300")),
    }


# ============================================================================ parsing
def parse_report(md: str):
    meta = {}
    m = re.search(r"^#\s+(.+)$", md, re.M)
    meta["title"] = m.group(1).strip() if m else "Penetration Test Report"
    m = re.search(r"Generated at\*\*:\s*(.+)", md)
    meta["generated_at"] = m.group(1).strip() if m else ""
    m = re.search(r"https?://[0-9A-Za-z.\-]+(?::\d+)?", md)
    meta["target"] = m.group(0) if m else ""
    findings = [{"num": int(x.group(1)), "severity": x.group(2).upper(), "title": x.group(3).strip()}
                for x in FINDING_RE.finditer(md)]
    return meta, findings


def count_severity(findings):
    c = {}
    for f in findings:
        c[f["severity"]] = c.get(f["severity"], 0) + 1
    return c


# ============================================================================ glossary (결정적 번역)
GLOSS_HEADINGS = {
    "overview": "개요", "impact": "영향", "measured impact": "실측 영향",
    "affected scope": "영향 범위", "reproduction steps": "재현 단계", "evidence": "근거",
    "root cause analysis": "근본 원인 분석", "root cause": "근본 원인", "remediation": "조치 권고",
    "coverage gaps": "커버리지 공백", "summary": "요약", "findings": "취약점 목록",
    "poc": "PoC", "recommendations": "권고 사항", "references": "참고 자료",
}
GLOSS_LABELS = {
    "finding record": "Finding 기록", "poe level": "PoE 레벨", "verification": "검증 상태",
    "proof": "증명", "verification note": "검증 메모", "task goal": "작업 목표",
    "generated at": "생성 시각", "poc / evidence": "PoC / 근거", "confidence rationale": "신뢰도 근거",
    "detailed report": "상세 리포트", "completeness": "완전성", "severity": "심각도",
}
GLOSS_VALUES = {
    "unverified": "미검증", "verified": "검증됨",
    "no bound traffic evidence": "바인딩된 트래픽 증거 없음",
    "no proof traffic bound": "바인딩된 증명 트래픽 없음",
}
GLOSS_LINES = {
    "_detailed report truncated at 8 kib; read the full text from the finding record._":
        "_상세 리포트가 8 KiB에서 잘렸습니다. 전문은 finding record에서 확인하세요._",
}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip()).lower()


def _gloss(content: str, is_heading: bool):
    """사전으로 번역 가능하면 번역문, 아니면 None."""
    n = _norm(content)
    if n in GLOSS_LINES:
        return GLOSS_LINES[n]
    if is_heading and n in GLOSS_HEADINGS:
        return GLOSS_HEADINGS[n]
    # **Label:** / **Label**: value / Label: value(굵게)
    m = re.match(r"^\*\*(.+?)\*\*\s*(:?)\s*(.*)$", content.strip())
    if m:
        label = m.group(1).rstrip(":").strip()
        inner_colon = m.group(1).strip().endswith(":")
        val = m.group(3)
        lk = _norm(label)
        if lk in GLOSS_LABELS:
            new_label = GLOSS_LABELS[lk] + (":" if inner_colon else "")
            if not val:
                return f"**{new_label}**{m.group(2)}"
            vk = _norm(val)
            if vk in GLOSS_VALUES:
                return f"**{new_label}**{m.group(2)} {GLOSS_VALUES[vk]}"
            return ("LABEL", f"**{new_label}**{m.group(2)} ", val)  # 라벨은 사전, 값은 필요 시 LLM
    return None


# ============================================================================ english detection
_INLINE_CODE = re.compile(r"`[^`\n]+`")
_URL = re.compile(r"https?://\S+")


_STOP = set("""the a an of to in on at by for with from and or but is are was were be been being this that these
those it its as not no into via than then so if when which who whose what where how any all each other another
can could may might must should would will has have had does did do your our their my his her we you they he she
only also both such per after before over under without within between during because""".split())


def _needs_translation(text: str, is_heading: bool = False) -> bool:
    """실제 영어 문장인지 판정. 한국어 문장 속 제품명/용어(OWASP Juice Shop 등)는 제외."""
    t = _URL.sub(" ", _INLINE_CODE.sub(" ", text))
    hangul = len(re.findall(r"[가-힣]", t))
    latin = len(re.findall(r"[A-Za-z]", t))
    if is_heading:
        return hangul == 0 and latin >= 3
    if latin < 10 or hangul / (hangul + latin) >= 0.15:
        return False
    words = re.findall(r"[A-Za-z][A-Za-z'-]*", t)
    stop = sum(1 for w in words if w.lower() in _STOP)
    if stop >= 2:
        return True
    lower = sum(1 for w in words if w[0].islower() and len(w) > 2)
    return hangul == 0 and lower >= 1


GLOSS_PREFIX = [("confirmed findings:", "확인된 취약점:"), ("assets:", "자산:"),
                ("proof basis:", "증명 근거:"), ("ledger entries:", "원장 항목:")]


# ============================================================================ segmentation
_PREFIX_RE = re.compile(r"^(\s*(?:#{1,6}\s+|>\s*|[-*+]\s+(?:\[[ xX]\]\s+)?|\d+[.)]\s+)*)(.*)$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def build_plan(md: str):
    """번역할 조각(segment) 목록과, 사전으로 즉시 바뀌는 줄을 만든다.
    반환: lines(list), direct{line_idx: new_line}, segs[list of dict]
    """
    lines = md.split("\n")
    direct, segs = {}, []
    in_code, fence = False, ""
    for i, line in enumerate(lines):
        s = line.lstrip()
        if s.startswith("```") or s.startswith("~~~"):
            mark = s[:3]
            if not in_code:
                in_code, fence = True, mark
            elif s.startswith(fence):
                in_code = False
            continue
        if in_code or not s:
            continue
        # 표
        if s.startswith("|"):
            if _TABLE_SEP.match(s):
                continue
            cells = line.split("|")
            for ci, cell in enumerate(cells):
                if cell.strip() and _needs_translation(cell):
                    segs.append({"kind": "cell", "line": i, "cell": ci, "src": cell.strip()})
            continue
        fh = FINDING_RE.match(line)
        if fh:  # '### N. [SEV] 제목' → 제목만 번역 대상
            prefix, content, is_heading = line[:fh.start(3)], fh.group(3), True
        else:
            m = _PREFIX_RE.match(line)
            prefix, content = m.group(1), m.group(2)
            is_heading = prefix.strip().startswith("#")
        if not content.strip():
            continue
        for k, v in GLOSS_PREFIX:
            if content.lower().startswith(k):
                prefix, content = prefix + v + " ", content[len(k):].lstrip()
                if not _needs_translation(content):
                    direct[i] = prefix + content
                    content = ""
                break
        if not content.strip():
            continue
        g = _gloss(content, is_heading)
        if isinstance(g, str):
            direct[i] = prefix + g
            continue
        if isinstance(g, tuple):  # 라벨 사전 + 값
            _, lab, val = g
            if _needs_translation(val):
                segs.append({"kind": "line", "line": i, "prefix": prefix + lab, "src": val})
            else:
                direct[i] = prefix + lab + val
            continue
        if _needs_translation(content, is_heading):
            segs.append({"kind": "line", "line": i, "prefix": prefix, "src": content})
    return lines, direct, segs


# ============================================================================ protection
def _protect(text: str):
    toks = []

    def rep(m):
        toks.append(m.group(0))
        return f"⟦{len(toks) - 1}⟧"

    t = _INLINE_CODE.sub(rep, text)
    t = _URL.sub(rep, t)
    return t, toks


def _unprotect(text: str, toks: list):
    """토큰이 정확히 1회씩 남아 있어야 성공. 아니면 None."""
    for i in range(len(toks)):
        if text.count(f"⟦{i}⟧") != 1:
            return None
    for i, tk in enumerate(toks):
        text = text.replace(f"⟦{i}⟧", tk)
    if re.search(r"⟦\d+⟧", text):
        return None
    return text


def _valid(src: str, out: str) -> bool:
    if not out or not out.strip():
        return False
    if not re.search(r"[가-힣]", out):            # 번역 안 됨
        return False
    if len(out) < 0.2 * len(src):                  # 잘림 의심
        return False
    if src.count("**") % 2 == 0 and out.count("**") % 2 == 1:  # 굵게 깨짐
        return False
    return True


# ============================================================================ LLM
class Truncated(Exception):
    pass


def llm_chat(cfg: dict, system: str, user: str, max_tokens: int = 4096, temperature: float = 0.1) -> str:
    url = f"{str(cfg['base_url']).rstrip('/')}/chat/completions"
    headers = {"Authorization": f"Bearer {cfg.get('api_key', 'EMPTY')}"}
    payload = {
        "model": cfg["model"],
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": temperature,
        "max_tokens": max_tokens,
        # Qwen3 하이브리드 모델: 사고 끄기(사고 토큰이 출력 예산을 잡아먹어 잘리는 문제 방지)
        "chat_template_kwargs": {"enable_thinking": False},
    }
    timeout = int(cfg.get("timeout", 300))
    r = requests.post(url, json=payload, headers=headers, timeout=timeout)
    if r.status_code == 400:  # 서버가 chat_template_kwargs를 모르면 빼고 재요청
        payload.pop("chat_template_kwargs", None)
        r = requests.post(url, json=payload, headers=headers, timeout=timeout)
    r.raise_for_status()
    ch = r.json()["choices"][0]
    msg = ch["message"]
    content = msg.get("content") or ""
    content = re.sub(r"<think>.*?</think>", "", content, flags=re.S)
    content = re.sub(r"^.*?</think>", "", content, flags=re.S)  # 여는 태그 없이 닫힘만 있는 경우
    if ch.get("finish_reason") == "length":
        raise Truncated("출력이 max_tokens에서 잘림")
    return content.strip()


SYS_BATCH = (
    "당신은 보안 침투테스트 리포트 번역가입니다. 입력은 JSON 객체이며 각 값은 영어 문장/구절입니다.\n"
    "같은 키를 가진 JSON 객체로, 각 값을 자연스러운 한국어로 번역해 반환하세요.\n"
    "규칙:\n"
    "- 요약·생략·추가 없이 문장 전체를 그대로 번역한다.\n"
    "- ⟦0⟧, ⟦1⟧ 같은 토큰은 절대 바꾸거나 지우지 말고 알맞은 위치에 그대로 둔다.\n"
    "- **굵게** 표시는 유지한다.\n"
    "- 기술용어·취약점명·제품명·HTTP 메서드·상태코드·파라미터명(JWT, IDOR, BOLA, SQL Injection, CWE-79, "
    "SPA, headless Chromium 등)은 원문 그대로 둔다.\n"
    "- JSON 객체 하나만 출력한다. 설명·코드펜스 금지."
)
SYS_ONE = (
    "다음 보안 리포트 문장을 자연스러운 한국어로 번역하세요. 요약·생략 없이 전체를 번역하고, "
    "⟦0⟧ 같은 토큰과 **굵게** 표시는 그대로 두며, 기술용어·제품명·파라미터명은 원문 그대로 둡니다. "
    "번역문만 출력하세요."
)


def _parse_json_obj(text: str) -> dict:
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.S)
    s, e = t.find("{"), t.rfind("}")
    if s != -1 and e > s:
        t = t[s:e + 1]
    return json.loads(t)


def _with_retry(fn, attempts=RETRY_ATTEMPTS):
    last = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(0.8 * (i + 1))
    raise last


def _translate_one(cfg, prot: str) -> str:
    return _with_retry(lambda: llm_chat(cfg, SYS_ONE, prot, max_tokens=2048))


def translate_segments(cfg, segs, progress=None, base=0, total=1):
    """segs 각각에 'out'(번역문 또는 None) 채움. 실패하면 None → 원문 유지."""
    prepared = []
    for sg in segs:
        prot, toks = _protect(sg["src"])
        prepared.append((sg, prot, toks))

    # 배치 구성
    batches, cur, size = [], [], 0
    for p in prepared:
        if cur and (size + len(p[1]) > BATCH_CHARS or len(cur) >= BATCH_ITEMS):
            batches.append(cur)
            cur, size = [], 0
        cur.append(p)
        size += len(p[1])
    if cur:
        batches.append(cur)

    stats = {"ok": 0, "fallback": 0}
    for bi, batch in enumerate(batches):
        if progress:
            progress("translate", base + bi, total, f"영어 문장 번역 중 ({bi + 1}/{len(batches)} 묶음)")
        req = {str(k): p[1] for k, p in enumerate(batch)}
        got = {}
        try:
            got = _with_retry(lambda: _parse_json_obj(
                llm_chat(cfg, SYS_BATCH, json.dumps(req, ensure_ascii=False), max_tokens=4096)))
        except Exception:  # noqa: BLE001
            got = {}
        for k, (sg, prot, toks) in enumerate(batch):
            out = got.get(str(k)) if isinstance(got, dict) else None
            res = _unprotect(out, toks) if isinstance(out, str) else None
            if res is None or not _valid(sg["src"], res):
                # 배치 결과가 부실하면 해당 문장만 단건 재시도
                try:
                    res = _unprotect(_translate_one(cfg, prot), toks)
                except Exception:  # noqa: BLE001
                    res = None
                if res is not None and not _valid(sg["src"], res):
                    res = None
            sg["out"] = res.strip() if res else None
            stats["ok" if res else "fallback"] += 1
    return stats


def apply_plan(lines, direct, segs) -> str:
    out = list(lines)
    for i, v in direct.items():
        out[i] = v
    cells = {}
    for sg in segs:
        if sg.get("out") is None:
            if sg["kind"] == "line" and sg["line"] not in direct:
                # 라벨만 사전 번역된 경우(prefix에 라벨 포함) → 라벨 번역 + 원문 값
                out[sg["line"]] = sg["prefix"] + sg["src"]
            continue
        if sg["kind"] == "line":
            out[sg["line"]] = sg["prefix"] + sg["out"]
        else:
            cells.setdefault(sg["line"], {})[sg["cell"]] = sg["out"]
    for li, mp in cells.items():
        parts = out[li].split("|")
        for ci, txt in mp.items():
            if ci < len(parts):
                lead = " " if parts[ci].startswith(" ") else ""
                trail = " " if parts[ci].endswith(" ") else ""
                parts[ci] = lead + txt.replace("|", "/") + trail
        out[li] = "|".join(parts)
    return "\n".join(out)


def translate_md(md: str, cfg: dict = None, progress=None):
    """원문 md를 보존한 채 영어 줄만 번역한 md와 통계를 반환."""
    cfg = cfg or _env_cfg()
    lines, direct, segs = build_plan(md)
    nb = max(1, -(-sum(len(s["src"]) for s in segs) // BATCH_CHARS)) if segs else 0
    total = nb + 1
    if progress:
        progress("parse", 0, total, f"번역 대상 {len(segs)}개 문장 / 사전 치환 {len(direct)}줄")
    stats = translate_segments(cfg, segs, progress, 0, total) if segs else {"ok": 0, "fallback": 0}
    out = apply_plan(lines, direct, segs)
    stats.update(segments=len(segs), direct=len(direct))
    return out, stats


def strip_sections(md: str) -> str:
    """결과에 필요 없는 부분 제거: 'Task goal'(작업 목표) 목록, '## Coverage gaps' 섹션."""
    lines = md.split("\n")
    out, i = [], 0
    while i < len(lines):
        if re.match(r"^\s*-\s+\*\*Task goal\*\*\s*:", lines[i], re.I):
            i += 1
            # 다음 굵은 라벨 항목(- **Generated at**: …)·헤딩·빈 줄 전까지가 작업 목표 내용
            while i < len(lines) and lines[i].strip() and not re.match(r"^\s*(-\s+\*\*[^*]+\*\*\s*:|#)", lines[i]):
                i += 1
            continue
        if re.match(r"^##\s+Coverage gaps\s*$", lines[i], re.I):
            i += 1
            while i < len(lines) and not re.match(r"^#{1,2}\s", lines[i]):
                i += 1
            continue
        out.append(lines[i])
        i += 1
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).rstrip() + "\n"


def summarize_report(md: str, cfg: dict = None, progress=None):
    """앱 진입점. (meta, doc) 반환. doc = {md_ko, findings, stats}"""
    md = strip_sections(md)
    meta, findings = parse_report(md)
    md_ko, stats = translate_md(md, cfg, progress)
    if progress:
        progress("done", 1, 1, "완료")
    return meta, {"md_ko": md_ko, "findings": findings, "stats": stats}


# ============================================================================ render
try:
    from markdown_it import MarkdownIt

    _MD = MarkdownIt("commonmark", {"html": False, "linkify": False, "breaks": True}).enable("table")

    def _md(text: str) -> str:
        # html=False: 리포트 안의 <img onerror=> 같은 원문 HTML은 실행되지 않고 글자로 표시
        return _MD.render(str(text or ""))
except Exception:  # noqa: BLE001
    def _md(text: str) -> str:
        return "<pre>" + html.escape(str(text or "")) + "</pre>"


def split_document(md_ko: str):
    """번역된 md를 (머리말, [finding 블록], 꼬리말)로 분할. 내용은 1바이트도 버리지 않는다."""
    marks = list(FINDING_RE.finditer(md_ko))
    if not marks:
        return md_ko, [], ""
    head = md_ko[:marks[0].start()]
    blocks = []
    for i, mk in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(md_ko)
        body = md_ko[mk.end():end]
        blocks.append({"num": int(mk.group(1)), "severity": mk.group(2).upper(),
                       "title": mk.group(3).strip(), "body": body})
    tail = ""
    last = blocks[-1]
    tm = re.search(r"^##\s+(커버리지 공백|Coverage gaps)\s*$", last["body"], re.M)
    if tm:
        tail = last["body"][tm.start():]
        last["body"] = last["body"][:tm.start()]
    return head, blocks, tail


def _clean_head(head: str) -> str:
    """머리말에서 문서 제목(H1)과 '## 취약점 목록' 헤딩만 제거(카드 UI가 대신 표시)."""
    h = re.sub(r"^#\s+.+\n?", "", head, count=1, flags=re.M)
    h = re.sub(r"^##\s+(취약점 목록|Findings)\s*$", "", h, flags=re.M)
    return h.strip()


def render_markdown(meta, doc) -> str:
    counts = count_severity(doc["findings"])
    stat = [f"전체 {len(doc['findings'])}건"] + [
        f"{SEV_KO.get(k, k)} {counts[k]}건" for k in sorted(counts, key=lambda x: SEV_ORDER.get(x, 9))]
    md = doc["md_ko"]
    # 첫 H1 바로 뒤에 통계 한 줄 삽입(본문은 그대로)
    m = re.search(r"^#\s+.+$", md, re.M)
    line = "\n\n> " + " · ".join(stat) + "\n"
    return (md[:m.end()] + line + md[m.end():]) if m else ("> " + " · ".join(stat) + "\n\n" + md)


def render_html(meta, doc) -> str:
    def esc(x):
        return html.escape(str(x or ""))

    findings = doc["findings"]
    counts = count_severity(findings)
    tiles = f'<div class="stat"><b>{len(findings)}</b><span>전체</span></div>'
    for k in sorted(counts, key=lambda x: SEV_ORDER.get(x, 9)):
        c = SEV_COLOR.get(k, "#5F5E5A")
        tiles += (f'<div class="stat" style="border-top:3px solid {c}">'
                  f'<b style="color:{c}">{counts[k]}</b><span>{SEV_KO.get(k, k)}</span></div>')

    head, blocks, tail = split_document(doc["md_ko"])
    head_html = _md(_clean_head(head))
    cards = []
    for b in blocks:
        color = SEV_COLOR.get(b["severity"], "#5F5E5A")
        cards.append(f"""
      <section class="finding">
        <div class="fhead" style="background:{color}">
          <span class="num">{b['num']}</span><span class="sev">{esc(SEV_KO.get(b['severity'], b['severity']))}</span>
          <h3>{esc(b['title'])}</h3>
        </div>
        <div class="fbody md">{_md(b['body'])}</div>
      </section>""")
    tail_html = f'<section class="plain md">{_md(tail)}</section>' if tail.strip() else ""
    st = doc.get("stats") or {}
    note = ""
    if st.get("fallback"):
        note = (f'<div class="warn">⚠ {st["fallback"]}개 문장은 번역 검증에 실패해 원문(영어)으로 남겼습니다.</div>')

    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(meta.get('title', '침투테스트 리포트'))} — 한국어</title>
<style>
  :root {{ color-scheme: light dark; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: -apple-system, "Apple SD Gothic Neo", "Noto Sans KR", "Malgun Gothic", sans-serif;
         margin: 0; padding: 24px 28px 48px; line-height: 1.75; color: #1b1b1a; background: #f4f2ec; font-size:15px; }}
  .page {{ max-width: 1080px; margin: 0 auto; }}
  h1 {{ font-size: 24px; font-weight: 600; margin: 0 0 4px; }}
  .rpt-head, .stat, .finding, .plain {{ background:#fff; border:1px solid #e6e4db; }}
  .rpt-head {{ border-left:6px solid #C0432A; border-radius:12px; padding:20px 24px; }}
  .meta {{ color:#6b6b64; font-size: 14px; margin-top:4px; }}
  .stats {{ display:flex; gap:12px; flex-wrap:wrap; margin:16px 0; }}
  .stat {{ flex:1 1 90px; min-width:90px; border-radius:10px; padding:12px 10px; text-align:center; }}
  .stat b {{ display:block; font-size:26px; font-weight:600; line-height:1.1; }}
  .stat span {{ font-size:12px; color:#6b6b64; }}
  .plain {{ border-radius:12px; padding:16px 22px; margin:14px 0; }}
  .finding {{ border-radius:12px; margin:16px 0; overflow:hidden; }}
  .fhead {{ display:flex; align-items:center; gap:10px; padding:12px 18px; color:#fff; }}
  .fhead .num {{ background:rgba(255,255,255,.25); width:26px; height:26px; border-radius:50%;
    display:flex; align-items:center; justify-content:center; font-weight:600; font-size:14px; flex:0 0 26px; }}
  .fhead .sev {{ font-size:12px; font-weight:600; background:rgba(0,0,0,.18); padding:2px 9px; border-radius:6px; white-space:nowrap; }}
  .fhead h3 {{ color:#fff; font-size:16px; font-weight:600; margin:0; }}
  .fbody {{ padding:16px 22px 20px; }}
  .warn {{ background:#FCEBEB; color:#A32D2D; border-radius:8px; padding:8px 12px; font-size:13px; margin:10px 0; }}
  .md > :first-child {{ margin-top:0; }} .md > :last-child {{ margin-bottom:0; }}
  .md h1 {{ font-size:17px; margin:22px 0 8px; padding-bottom:6px; border-bottom:1px solid #e6e4db; }}
  .md h2 {{ font-size:15.5px; margin:20px 0 8px; color:#7a5c00; }}
  .md h3, .md h4 {{ font-size:14.5px; margin:16px 0 6px; }}
  .md p {{ margin:8px 0; }}
  .md ul, .md ol {{ margin:8px 0; padding-left:22px; }} .md li {{ margin:4px 0; }}
  .md code {{ font-family: ui-monospace, "SFMono-Regular", Menlo, monospace; font-size:12.5px;
    background:#efece2; padding:1px 5px; border-radius:4px; word-break:break-all; }}
  .md pre {{ background:#f6f5ef; border:1px solid #e6e4db; border-radius:8px; padding:12px 14px; overflow-x:auto; margin:10px 0; }}
  .md pre code {{ background:none; padding:0; line-height:1.55; white-space:pre; word-break:normal; }}
  .md table {{ border-collapse:collapse; margin:10px 0; font-size:13.5px; }}
  .md th, .md td {{ border:1px solid #d9d6cc; padding:6px 10px; text-align:left; }}
  .md th {{ background:#efece2; }}
  .md blockquote {{ border-left:3px solid #d0ccc0; margin:10px 0; padding:2px 14px; color:#6b6b64; }}
  @media (prefers-color-scheme: dark) {{
    body {{ color:#e8e8e3; background:#151513; }}
    .rpt-head, .stat, .finding, .plain {{ background:#232320; border-color:#34332f; }}
    .md pre {{ background:#1a1a17; border-color:#34332f; }} .md code {{ background:#30302b; }}
    .md th, .md td {{ border-color:#3a3934; }} .md th {{ background:#2b2b27; }}
    .md h1 {{ border-color:#34332f; }} .md h2 {{ color:#e0b445; }} }}
  @media print {{ body {{ background:#fff; }} .md pre {{ white-space:pre-wrap; }}
    .md pre code {{ white-space:pre-wrap; }} }}
</style></head>
<body><div class="page">
  <div class="rpt-head">
    <h1>{esc(meta.get('title', '침투테스트 리포트'))}</h1>
    <div class="meta">{('대상 ' + esc(meta['target'])) if meta.get('target') else ''}{(' · 생성 ' + esc(meta['generated_at'])) if meta.get('generated_at') else ''}</div>
  </div>
  <div class="stats">{tiles}</div>
  {note}
  {f'<section class="plain md">{head_html}</section>' if head_html.strip() else ''}
  {''.join(cards)}
  {tail_html}
</div></body></html>"""


# ============================================================================ CLI
def main():
    import config
    ap = argparse.ArgumentParser(description="ARTEX 리포트 → 한국어(영어 줄만 번역, 원문 보존)")
    ap.add_argument("input")
    ap.add_argument("-o", "--outdir", default=".")
    ap.add_argument("--dry-run", action="store_true", help="LLM 없이 번역 대상만 출력")
    args = ap.parse_args()
    md = open(args.input, encoding="utf-8").read()
    if args.dry_run:
        lines, direct, segs = build_plan(md)
        print(f"사전 치환 {len(direct)}줄, 번역 대상 {len(segs)}개")
        for s in segs:
            print(f"  L{s['line'] + 1} [{s['kind']}] {s['src'][:90]}")
        return
    cfg = config.load_config()
    os.makedirs(args.outdir, exist_ok=True)
    meta, doc = summarize_report(md, cfg, progress=lambda *a: print("..", a[3]))
    open(os.path.join(args.outdir, "report_ko.md"), "w", encoding="utf-8").write(render_markdown(meta, doc))
    open(os.path.join(args.outdir, "report_ko.html"), "w", encoding="utf-8").write(render_html(meta, doc))
    print("stats:", doc["stats"])


if __name__ == "__main__":
    main()
