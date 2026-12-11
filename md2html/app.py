#!/usr/bin/env python3
"""ARTEX 리포트 한국어 요약 - 웹 서비스.

기능
- 관리자 로그인(.env: ADMIN_ID / ADMIN_PW)
- 좌측 사이드바 내비게이션(모든 페이지 공통, 결과 화면 포함)
- 설정 페이지: LLM 연결정보(url, key, model) 입력·저장(영속). 모델은 /v1/models에서 목록을 불러와 선택
- 리포트 입력: 파일 드래그&드롭 업로드 + 붙여넣기(textarea)
- 진행률 바: 백그라운드 작업 + 폴링
- 결과: 한국어 요약 리포트 + PDF 저장(인쇄) + HTML/MD 다운로드
- 이력: 생성된 요약을 보관하고 목록에서 다시 열람/다운로드
"""
import os
import time
import uuid
import html
import threading

import requests
from fastapi import FastAPI, UploadFile, File, Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, JSONResponse, Response
from starlette.middleware.sessions import SessionMiddleware

import summarizer
import config
import history

ADMIN_ID = os.environ.get("ADMIN_ID", "admin")
ADMIN_PW = os.environ.get("ADMIN_PW", "changeme")
SESSION_SECRET = os.environ.get("SESSION_SECRET", uuid.uuid4().hex)

app = FastAPI(title="ARTEX 리포트 한국어 요약")
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET, max_age=60 * 60 * 12)

JOBS: dict = {}


# ----------------------------------------------------------------------------- helpers
def _authed(request: Request) -> bool:
    return bool(request.session.get("auth"))


def _shell(title: str, body: str, active: str = "", wide: bool = False) -> str:
    def a(name, href, label):
        c = ' class="active"' if name == active else ""
        return f'<a{c} href="{href}">{label}</a>'
    inner_cls = "inner wide" if wide else "inner"
    nav = (
        f'<header class="topbar"><div class="{inner_cls}">'
        '<div class="brand"><span class="dot"></span>ARTEX 리포트 요약</div>'
        '<nav>'
        + a("home", "/", "새 요약") + a("history", "/history", "이력")
        + a("settings", "/settings", "설정")
        + '<a href="/logout">로그아웃</a>'
        + '</nav></div></header>'
    )
    cont = "container wide" if wide else "container"
    return _doc(title, f'{nav}<main class="{cont}">{body}</main>')


def _centered(title: str, body: str) -> str:
    return _doc(title, f'<div class="center">{body}</div>')


def _doc(title: str, inner: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(title)}</title>
<style>
 :root{{ color-scheme:light dark;
   --bg:#f5f4ef; --card:#fff; --bd:#e7e5dc; --tx:#20201e; --mut:#77756e;
   --acc:#C0432A; --accd:#a5381f; --sec:#efede6; --sech:#e4e1d7; --code:#f0eee7;
   --sh:0 1px 2px rgba(40,36,30,.05),0 1px 8px rgba(40,36,30,.04); }}
 @media(prefers-color-scheme:dark){{ :root{{
   --bg:#161614; --card:#232320; --bd:#35342f; --tx:#e9e8e3; --mut:#a4a29a;
   --acc:#dc5e40; --accd:#c44c30; --sec:#2c2c27; --sech:#36352f; --code:#15150f;
   --sh:0 1px 2px rgba(0,0,0,.3); }} }}
 *{{box-sizing:border-box;}}
 body{{margin:0;font-family:-apple-system,"Apple SD Gothic Neo","Noto Sans KR","Malgun Gothic",sans-serif;
   background:var(--bg);color:var(--tx);line-height:1.65;-webkit-font-smoothing:antialiased;}}
 a{{color:var(--acc);}}
 .topbar{{position:sticky;top:0;z-index:20;background:var(--card);border-bottom:1px solid var(--bd);}}
 .topbar .inner{{max-width:960px;margin:0 auto;padding:0 24px;height:58px;display:flex;align-items:center;justify-content:space-between;}}
 .topbar .inner.wide{{max-width:1200px;}}
 .brand{{font-weight:600;font-size:15.5px;display:flex;align-items:center;gap:9px;}}
 .brand .dot{{width:11px;height:11px;border-radius:3px;background:var(--acc);}}
 .topbar nav{{display:flex;gap:2px;}}
 .topbar nav a{{padding:8px 14px;border-radius:9px;text-decoration:none;color:var(--mut);font-size:14px;font-weight:500;transition:.12s;}}
 .topbar nav a:hover{{background:var(--sec);color:var(--tx);}} .topbar nav a.active{{background:var(--acc);color:#fff;}}
 .container{{max-width:960px;margin:0 auto;padding:28px 24px 72px;}} .container.wide{{max-width:1200px;}}
 .center{{min-height:100vh;display:flex;align-items:center;justify-content:center;padding:24px;}}
 .center .box{{width:100%;max-width:360px;}}
 h1{{font-size:22px;font-weight:600;margin:2px 0 3px;}} p.sub{{color:var(--mut);margin:0 0 18px;font-size:14.5px;}}
 .box,.card{{background:var(--card);border:1px solid var(--bd);border-radius:14px;padding:24px;box-shadow:var(--sh);}}
 label{{display:block;font-size:13px;font-weight:600;margin:14px 0 5px;}}
 input[type=text],input[type=password],textarea,select{{width:100%;padding:10px 12px;border:1px solid var(--bd);
   border-radius:9px;font-size:14px;font-family:inherit;background:var(--card);color:var(--tx);}}
 input:focus,textarea:focus,select:focus{{outline:none;border-color:var(--acc);box-shadow:0 0 0 3px rgba(192,67,42,.13);}}
 textarea{{min-height:240px;font-family:ui-monospace,monospace;font-size:13px;resize:vertical;}}
 button,.btn{{font-size:14px;font-weight:500;padding:10px 18px;border:0;border-radius:9px;background:var(--acc);color:#fff;
   cursor:pointer;text-decoration:none;display:inline-block;transition:.12s;white-space:nowrap;}}
 button:hover,.btn:hover{{background:var(--accd);}} button:disabled{{opacity:.5;cursor:default;}}
 .btn.sm{{padding:7px 12px;font-size:13px;}}
 .row-actions{{display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end;}}
 button.secondary,.btn.secondary{{background:var(--sec);color:var(--tx);}} button.secondary:hover,.btn.secondary:hover{{background:var(--sech);}}
 .tabs{{display:inline-flex;gap:4px;background:var(--sec);padding:4px;border-radius:11px;margin-bottom:18px;}}
 .tab{{padding:7px 16px;border:0;border-radius:8px;cursor:pointer;font-size:14px;font-weight:500;background:transparent;color:var(--mut);}}
 .tab.active{{background:var(--card);color:var(--tx);box-shadow:var(--sh);}}
 .hidden{{display:none;}} code{{background:var(--code);padding:1px 6px;border-radius:5px;font-family:ui-monospace,monospace;font-size:.9em;}}
 .drop{{border:2px dashed var(--bd);border-radius:12px;padding:40px 24px;text-align:center;color:var(--mut);cursor:pointer;transition:.15s;}}
 .drop:hover{{border-color:var(--acc);color:var(--acc);}} .drop.over{{border-color:var(--acc);background:rgba(192,67,42,.07);color:var(--acc);}}
 .drop .ic{{display:block;margin:0 auto 10px;opacity:.7;}}
 .bar-wrap{{background:var(--sec);border-radius:999px;height:12px;overflow:hidden;margin:12px 0 6px;}}
 .bar{{height:100%;width:0;background:var(--acc);transition:width .3s;border-radius:999px;}}
 .err{{color:#c0392b;font-size:14px;margin-top:10px;}} .muted{{color:var(--mut);font-size:13px;}}
 table{{width:100%;border-collapse:collapse;margin-top:4px;}} th,td{{text-align:left;padding:12px 10px;border-bottom:1px solid var(--bd);font-size:14px;vertical-align:top;}}
 th{{color:var(--mut);font-weight:600;font-size:12.5px;}} tr:last-child td{{border-bottom:0;}}
 .chip{{display:inline-block;color:#fff;font-size:12px;padding:2px 9px;border-radius:999px;margin:0 4px 2px 0;}}
 .result-actions{{display:flex;gap:8px;margin:0 0 14px;flex-wrap:wrap;}}
 iframe.report{{width:100%;height:calc(100vh - 230px);min-height:520px;border:1px solid var(--bd);border-radius:14px;background:var(--card);box-shadow:var(--sh);}}
</style></head><body>{inner}</body></html>"""


SEV_COLOR = summarizer.SEV_COLOR
SEV_KO = summarizer.SEV_KO
SEV_ORDER = summarizer.SEV_ORDER


def _count_chips(counts: dict) -> str:
    return "".join(
        f'<span class="chip" style="background:{SEV_COLOR.get(k, "#5F5E5A")}">{SEV_KO.get(k, k)} {v}</span>'
        for k, v in sorted((counts or {}).items(), key=lambda kv: SEV_ORDER.get(kv[0], 9))
    )


# ----------------------------------------------------------------------------- auth
LOGIN_BODY = """
<div class="box"><h1>로그인</h1><p class="sub">ARTEX 리포트 요약 — 관리자</p>
<form method="post" action="/login">
 <label>아이디</label><input type="text" name="username" autofocus required>
 <label>비밀번호</label><input type="password" name="password" required>
 {err}<button type="submit" style="margin-top:14px;">로그인</button>
</form></div>"""


@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    if _authed(request):
        return RedirectResponse("/", status_code=303)
    return _centered("로그인", LOGIN_BODY.format(err=""))


@app.post("/login", response_class=HTMLResponse)
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    if username == ADMIN_ID and password == ADMIN_PW:
        request.session["auth"] = True
        return RedirectResponse("/", status_code=303)
    return _centered("로그인", LOGIN_BODY.format(err='<p class="err">아이디 또는 비밀번호가 올바르지 않습니다.</p>'))


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@app.get("/health", response_class=PlainTextResponse)
def health():
    return "ok"


# ----------------------------------------------------------------------------- settings
def settings_body(cfg, saved=False):
    msg = '<p class="muted">저장되었습니다.</p>' if saved else ""
    return f"""
<h1>설정</h1><p class="sub">로컬 LLM(OpenAI 호환) 연결 정보</p>
<div class="box"><form method="post" action="/settings">
 <label>Base URL</label>
 <input type="text" id="base_url" name="base_url" value="{html.escape(cfg['base_url'])}" placeholder="http://host.docker.internal:8000/v1">
 <label>API Key</label>
 <input type="text" id="api_key" name="api_key" value="{html.escape(str(cfg['api_key']))}" placeholder="sk-...">
 <label>Model name</label>
 <div style="display:flex;gap:8px;align-items:center;">
   <input type="text" id="model" name="model" list="model_list" value="{html.escape(cfg['model'])}" placeholder="qwen3-30b-a3b" style="flex:1;">
   <button type="button" class="secondary" onclick="loadModels()" style="white-space:nowrap;">목록 불러오기</button>
 </div>
 <datalist id="model_list"></datalist>
 <div id="model_msg" class="muted" style="margin-top:6px;"></div>
 <label>Timeout (초)</label>
 <input type="text" name="timeout" value="{html.escape(str(cfg['timeout']))}">
 {msg}<button type="submit" style="margin-top:14px;">저장</button>
</form></div>
<p class="muted">저장 값은 서버 설정 파일에 보관되어 재기동에도 유지됩니다. "목록 불러오기"는 입력한 Base URL/Key로 <code>/v1/models</code>를 조회합니다 — 여기 나오는 이름을 그대로 써야 404(모델 없음)가 안 납니다.</p>
<script>
async function loadModels(){{
  const msg=document.getElementById('model_msg'); msg.textContent='불러오는 중…';
  const fd=new FormData();
  fd.append('base_url',document.getElementById('base_url').value);
  fd.append('api_key',document.getElementById('api_key').value);
  let r;
  try{{ r=await (await fetch('/settings/models',{{method:'POST',body:fd}})).json(); }}
  catch(e){{ msg.textContent='조회 실패: '+e; return; }}
  if(r.error){{ msg.textContent='조회 실패: '+r.error; return; }}
  const dl=document.getElementById('model_list'); dl.innerHTML='';
  const inp=document.getElementById('model');
  (r.models||[]).forEach(m=>{{const o=document.createElement('option');o.value=m;dl.appendChild(o);}});
  if((r.models||[]).length){{
     if(!r.models.includes(inp.value)) inp.value=r.models[0];
     msg.textContent='모델 '+r.models.length+'개 — 입력창을 클릭해 목록에서 선택하거나 직접 입력하세요.'; }}
  else {{ msg.textContent='모델 목록이 비어 있습니다.'; }}
}}
</script>"""


@app.get("/settings", response_class=HTMLResponse)
def settings_get(request: Request):
    if not _authed(request):
        return RedirectResponse("/login", status_code=303)
    return _shell("설정", settings_body(config.load_config()), active="settings")


@app.post("/settings", response_class=HTMLResponse)
def settings_post(request: Request, base_url: str = Form(""), api_key: str = Form(""),
                  model: str = Form(""), timeout: str = Form("")):
    if not _authed(request):
        return RedirectResponse("/login", status_code=303)
    cfg = config.save_config({"base_url": base_url, "api_key": api_key, "model": model, "timeout": timeout})
    return _shell("설정", settings_body(cfg, saved=True), active="settings")


@app.post("/settings/models")
def settings_models(request: Request, base_url: str = Form(""), api_key: str = Form("")):
    if not _authed(request):
        return JSONResponse({"error": "unauth"}, status_code=401)
    base_url = (base_url or config.load_config()["base_url"]).rstrip("/")
    try:
        r = requests.get(f"{base_url}/models",
                         headers={"Authorization": f"Bearer {api_key or 'EMPTY'}"}, timeout=15)
        r.raise_for_status()
        models = [m.get("id") for m in r.json().get("data", []) if m.get("id")]
        return JSONResponse({"models": models})
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": str(e)})


# ----------------------------------------------------------------------------- main (input)
MAIN_BODY = """
<h1>리포트 한국어 요약</h1>
<p class="sub">ARTEX 리포트를 업로드하거나 붙여넣으면 로컬 LLM이 한국어로 요약·번역합니다.</p>
<div class="box">
 <div class="tabs">
   <button class="tab active" id="tab-file" onclick="showTab('file')">파일 업로드</button>
   <button class="tab" id="tab-paste" onclick="showTab('paste')">붙여넣기</button>
 </div>
 <div id="pane-file">
   <div class="drop" id="drop">
     <svg class="ic" width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M7 9l5-5 5 5"/><path d="M12 4v12"/></svg>
     <div><b>.md 파일을 드래그 &amp; 드롭</b> 하거나 클릭해서 선택</div>
     <div class="muted" id="fname" style="margin-top:6px;"></div>
   </div>
   <input type="file" id="file" accept=".md,.markdown,.txt" class="hidden">
 </div>
 <div id="pane-paste" class="hidden">
   <label>리포트 Markdown 붙여넣기</label>
   <textarea id="text" placeholder="# Penetration Test Report ... 리포트 전문을 붙여넣으세요"></textarea>
 </div>
 <button id="go" onclick="start()" style="margin-top:14px;">한국어 요약 생성</button>
 <div id="progress" class="hidden" style="margin-top:16px;">
   <div class="bar-wrap"><div class="bar" id="bar"></div></div>
   <div class="muted" id="plabel">시작 중…</div>
 </div>
 <div class="err" id="err"></div>
</div>
<script>
let mode='file', picked=null;
function showTab(m){ mode=m;
  document.getElementById('tab-file').classList.toggle('active', m==='file');
  document.getElementById('tab-paste').classList.toggle('active', m==='paste');
  document.getElementById('pane-file').classList.toggle('hidden', m!=='file');
  document.getElementById('pane-paste').classList.toggle('hidden', m!=='paste');
}
const drop=document.getElementById('drop'), fileInput=document.getElementById('file');
drop.onclick=()=>fileInput.click();
fileInput.onchange=e=>{ picked=e.target.files[0]; document.getElementById('fname').textContent=picked?picked.name:''; };
['dragenter','dragover'].forEach(ev=>drop.addEventListener(ev,e=>{e.preventDefault();drop.classList.add('over');}));
['dragleave','drop'].forEach(ev=>drop.addEventListener(ev,e=>{e.preventDefault();drop.classList.remove('over');}));
drop.addEventListener('drop',e=>{ picked=e.dataTransfer.files[0]; document.getElementById('fname').textContent=picked?picked.name:''; });

// 뒤로가기(bfcache)로 돌아왔을 때 폼 초기화 → 다시 생성 가능
window.addEventListener('pageshow', ()=>{
  document.getElementById('go').disabled=false;
  document.getElementById('progress').classList.add('hidden');
  document.getElementById('err').textContent=''; setBar(0,'');
});

async function start(){
  const err=document.getElementById('err'); err.textContent='';
  const fd=new FormData();
  if(mode==='file'){ if(!picked){err.textContent='파일을 선택하세요.';return;} fd.append('file',picked); }
  else { const t=document.getElementById('text').value.trim(); if(!t){err.textContent='내용을 붙여넣으세요.';return;} fd.append('text',t); }
  document.getElementById('go').disabled=true;
  document.getElementById('progress').classList.remove('hidden'); setBar(5,'업로드 중…');
  let res;
  try{ res=await (await fetch('/summarize',{method:'POST',body:fd})).json(); }
  catch(e){ err.textContent='요청 실패: '+e; reset(); return; }
  if(res.error){ err.textContent=res.error; reset(); return; }
  setBar(100,'진행 화면으로 이동…');
  window.location='/job/'+res.job_id;   // 진행은 전용 페이지에서. 다른 메뉴로 이동해도 백그라운드 유지
}
function setBar(p,label){ document.getElementById('bar').style.width=p+'%'; if(label!==undefined)document.getElementById('plabel').textContent=label; }
function reset(){ document.getElementById('go').disabled=false; }
</script>"""


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    if not _authed(request):
        return RedirectResponse("/login", status_code=303)
    return _shell("새 요약", MAIN_BODY, active="home")


def _run_job(job_id: str, md: str, cfg: dict):
    def prog(stage, current, total, label=""):
        JOBS[job_id].update(stage=stage, current=current, total=total, label=label)
    try:
        meta, doc = summarizer.summarize_report(md, cfg, progress=prog)
        counts = summarizer.count_severity(doc["findings"])
        html_doc = summarizer.render_html(meta, doc)
        md_doc = summarizer.render_markdown(meta, doc)
        hid = history.save_entry(meta, html_doc, md_doc, counts)
        JOBS[job_id].update(state="done", hid=hid)
    except Exception as e:  # noqa: BLE001
        JOBS[job_id].update(state="error", error=str(e))


@app.post("/summarize")
async def summarize(request: Request, file: UploadFile = File(None), text: str = Form("")):
    if not _authed(request):
        return JSONResponse({"error": "인증이 필요합니다."}, status_code=401)
    md = ""
    if file is not None:
        md = (await file.read()).decode("utf-8", errors="replace")
    elif text:
        md = text
    if not md.strip():
        return JSONResponse({"error": "리포트 내용이 비어 있습니다."}, status_code=400)
    meta, findings = summarizer.parse_report(md)
    job_id = uuid.uuid4().hex
    JOBS[job_id] = {
        "state": "running", "stage": "parse", "current": 0, "total": len(findings) + 1,
        "label": "대기 중…", "title": meta.get("title", "리포트"), "target": meta.get("target", ""),
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    threading.Thread(target=_run_job, args=(job_id, md, config.load_config()), daemon=True).start()
    return JSONResponse({"job_id": job_id})


@app.get("/progress/{job_id}")
def progress(request: Request, job_id: str):
    if not _authed(request):
        return JSONResponse({"error": "unauth"}, status_code=401)
    j = JOBS.get(job_id)
    if not j:
        return JSONResponse({"state": "error", "error": "작업을 찾을 수 없습니다."}, status_code=404)
    return JSONResponse({k: j.get(k) for k in ("state", "stage", "current", "total", "label", "error", "hid")})


# ----------------------------------------------------------------------------- job progress page
JOB_BODY = """
<h1>요약 진행 중</h1>
<p class="sub">__TITLE__ · __TARGET__</p>
<div class="box">
  <div class="bar-wrap"><div class="bar" id="bar"></div></div>
  <div class="muted" id="plabel">시작 중…</div>
  <p class="muted" style="margin-top:12px;">다른 메뉴로 이동해도 <b>백그라운드에서 계속 진행</b>됩니다. 좌측 <b>이력</b>에서 언제든 다시 확인할 수 있어요.</p>
  <div class="err" id="err"></div>
</div>
<script>
const JID="__JID__";
async function poll(){
  try{
    const s=await (await fetch('/progress/'+JID)).json();
    if(s.state==='error'){ document.getElementById('err').textContent='처리 실패: '+s.error; return; }
    const pct=s.total?Math.max(5,Math.round(s.current/s.total*100)):10;
    document.getElementById('bar').style.width=(s.state==='done'?100:pct)+'%';
    document.getElementById('plabel').textContent=s.label||'처리 중…';
    if(s.state==='done'){ window.location='/history/'+s.hid; return; }
  }catch(e){}
  setTimeout(poll,800);
}
poll();
</script>"""


@app.get("/job/{job_id}", response_class=HTMLResponse)
def job_view(request: Request, job_id: str):
    if not _authed(request):
        return RedirectResponse("/login", status_code=303)
    j = JOBS.get(job_id)
    if not j:
        return RedirectResponse("/history", status_code=303)
    if j.get("state") == "done" and j.get("hid"):
        return RedirectResponse(f"/history/{j['hid']}", status_code=303)
    body = (JOB_BODY.replace("__JID__", html.escape(job_id))
            .replace("__TITLE__", html.escape(j.get("title", "")))
            .replace("__TARGET__", html.escape(j.get("target", ""))))
    return _shell("진행 중", body, active="history")


# ----------------------------------------------------------------------------- history
@app.get("/history", response_class=HTMLResponse)
def history_list(request: Request):
    if not _authed(request):
        return RedirectResponse("/login", status_code=303)
    running = sorted(
        [(jid, j) for jid, j in JOBS.items() if j.get("state") == "running"],
        key=lambda t: t[1].get("created", ""), reverse=True,
    )
    entries = history.list_entries()
    if not running and not entries:
        return _shell("이력", '<h1>요약 이력</h1><div class="box">아직 생성된 요약이 없습니다.</div>', active="history")

    run_rows = "".join(
        f"<tr><td>{html.escape(j.get('created', ''))}</td>"
        f"<td>{html.escape(j.get('title', ''))}<div class='muted'>{html.escape(j.get('target', ''))}</div></td>"
        f"<td><span class='chip' style='background:#B07B14'>진행 중 "
        f"{int((j.get('current', 0) / (j.get('total') or 1)) * 100)}%</span></td>"
        f"<td><a class='btn' href='/job/{html.escape(jid)}'>진행 보기</a></td></tr>"
        for jid, j in running
    )
    rows = "".join(
        f"<tr><td>{html.escape(e['created'])}</td>"
        f"<td>{html.escape(e.get('title', ''))}<div class='muted'>{html.escape(e.get('target', ''))}</div></td>"
        f"<td>{_count_chips(e.get('counts', {}))}</td>"
        f"<td><div class='row-actions'>"
        f"<a class='btn sm' href='/history/{html.escape(e['id'])}'>보기</a>"
        f"<button class='btn secondary sm' data-id='{html.escape(e['id'])}' "
        f"data-title=\"{html.escape(e.get('title', ''))}\" onclick='renameEntry(this)'>이름변경</button>"
        f"<button class='btn secondary sm' data-id='{html.escape(e['id'])}' onclick='delEntry(this)'>삭제</button>"
        f"</div></td></tr>"
        for e in entries
    )
    script = (
        "<script>"
        "function renameEntry(b){var id=b.dataset.id,cur=b.dataset.title||'';"
        "var t=prompt('새 이력 이름',cur);if(t===null)return;t=t.trim();if(!t)return;"
        "var fd=new FormData();fd.append('title',t);"
        "fetch('/history/'+id+'/rename',{method:'POST',body:fd}).then(function(){location.reload();});}"
        "function delEntry(b){if(!confirm('이 이력을 삭제할까요? 되돌릴 수 없습니다.'))return;"
        "fetch('/history/'+b.dataset.id+'/delete',{method:'POST'}).then(function(){location.reload();});}"
        "</script>"
    )
    body = ('<h1>요약 이력</h1><div class="box"><table>'
            '<tr><th>생성 시각</th><th>리포트</th><th>상태</th><th style="text-align:right">작업</th></tr>'
            f'{run_rows}{rows}</table></div>' + script)
    return _shell("이력", body, active="history")


@app.get("/history/{eid}", response_class=HTMLResponse)
def history_view(request: Request, eid: str):
    if not _authed(request):
        return RedirectResponse("/login", status_code=303)
    e = history.get_entry(eid)
    if not e or history.get_doc(eid, "html") is None:
        return _shell("이력", '<div class="box">해당 요약을 찾을 수 없습니다. <a href="/history">목록</a></div>', active="history")
    body = f"""
<h1>{html.escape(e.get('title', '요약 결과'))}</h1>
<p class="sub">{html.escape(e.get('created', ''))} · {html.escape(e.get('target', ''))}</p>
<div class="result-actions">
  <button onclick="printReport()">PDF로 저장</button>
  <a class="btn secondary" href="/history/{html.escape(eid)}/download.html">HTML 다운로드</a>
  <a class="btn secondary" href="/history/{html.escape(eid)}/download.md">Markdown 다운로드</a>
</div>
<iframe class="report" id="report" src="/history/{html.escape(eid)}/raw"></iframe>
<script>function printReport(){{var f=document.getElementById('report');f.contentWindow.focus();f.contentWindow.print();}}</script>"""
    return _shell("요약 결과", body, active="history", wide=True)


@app.get("/history/{eid}/raw", response_class=HTMLResponse)
def history_raw(request: Request, eid: str):
    if not _authed(request):
        return RedirectResponse("/login", status_code=303)
    doc = history.get_doc(eid, "html")
    if doc is None:
        return HTMLResponse("<p>not found</p>", status_code=404)
    return HTMLResponse(doc)


@app.get("/history/{eid}/download.{ext}")
def history_download(request: Request, eid: str, ext: str):
    if not _authed(request):
        return RedirectResponse("/login", status_code=303)
    doc = history.get_doc(eid, ext)
    if doc is None:
        return PlainTextResponse("not found", status_code=404)
    media = "text/html" if ext == "html" else "text/markdown"
    return Response(
        content=doc.encode("utf-8"),
        media_type=f"{media}; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="summary_ko_{eid}.{ext}"'},
    )


@app.post("/history/{eid}/rename")
def history_rename(request: Request, eid: str, title: str = Form("")):
    if not _authed(request):
        return JSONResponse({"error": "unauth"}, status_code=401)
    ok = history.rename_entry(eid, title)
    return JSONResponse({"ok": ok})


@app.post("/history/{eid}/delete")
def history_delete(request: Request, eid: str):
    if not _authed(request):
        return JSONResponse({"error": "unauth"}, status_code=401)
    ok = history.delete_entry(eid)
    return JSONResponse({"ok": ok})
