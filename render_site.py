"""나만의 공고 페이지 렌더 + 암호화.

render_page(): 공고 + 경험 DB 분석 → 모바일 우선 HTML (평문, 로컬에서만 존재)
encrypt_page(): AES-256-GCM(PBKDF2-SHA256)으로 암호화한 껍데기 HTML → docs/index.html (공개 저장소에 올라가는 건 이것뿐)
"""
from __future__ import annotations

import base64
import html
import json
import os

E = html.escape
REC_ORDER = {"강력추천": 0, "추천": 1, "고민": 2, "비추천": 3}
STATUS_CLS = {"충족": "ok", "부분": "mid", "부족": "no"}
FONT = '<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">'

CSS = """
:root{--bg:#fafaf9;--ink:#1c1917;--sub:#57534e;--quiet:#a8a29e;--line:#e7e5e4;--card:#fff;--accent:#0f766e;--accent-bg:#ecfdf5;
--ok:#047857;--ok-bg:#ecfdf5;--mid:#b45309;--mid-bg:#fffbeb;--no:#be123c;--no-bg:#fff1f2}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:"Pretendard Variable",Pretendard,-apple-system,sans-serif;background:var(--bg);color:var(--ink);-webkit-font-smoothing:antialiased;
padding:env(safe-area-inset-top) 0 calc(40px + env(safe-area-inset-bottom));line-height:1.5}
.wrap{max-width:600px;margin:0 auto;padding:0 16px}
header{padding:26px 0 8px}
.date{font-size:12.5px;color:var(--quiet);font-variant-numeric:tabular-nums}
h1{font-size:23px;font-weight:700;letter-spacing:-.03em;line-height:1.35;margin-top:6px}
h1 em{font-style:normal;color:var(--accent)}
.lede{font-size:13px;color:var(--sub);margin-top:6px}
h2{font-size:13px;font-weight:700;color:var(--sub);margin:26px 0 10px;display:flex;gap:6px;align-items:baseline}
h2 span{color:var(--quiet);font-weight:600;font-variant-numeric:tabular-nums}
.top{display:grid;gap:10px}
.topcard{display:grid;grid-template-columns:auto 1fr;gap:14px;align-items:center;background:var(--card);border:1px solid var(--line);border-radius:18px;padding:16px;text-decoration:none;color:inherit}
.rank{font-size:12px;font-weight:700;color:var(--quiet);display:block}
.score{width:56px;height:56px;border-radius:50%;display:grid;place-items:center;font-weight:800;font-size:18px;font-variant-numeric:tabular-nums;
background:conic-gradient(var(--accent) calc(var(--v)*1%),#f0efed 0);position:relative}
.score::after{content:"";position:absolute;inset:5px;border-radius:50%;background:var(--card)}
.score b{position:relative;z-index:1}
.company{font-size:12.5px;font-weight:600;color:var(--accent)}
.title{font-size:16px;font-weight:700;letter-spacing:-.02em;line-height:1.35;margin-top:2px}
.why{font-size:12.5px;color:var(--sub);margin-top:4px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.chips{position:sticky;top:0;z-index:5;background:color-mix(in srgb,var(--bg) 92%,transparent);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);
display:flex;gap:6px;overflow-x:auto;padding:10px 16px;margin:18px -16px 0;scrollbar-width:none}
.chips::-webkit-scrollbar{display:none}
.chip{flex:none;border:1px solid var(--line);background:var(--card);color:var(--sub);font:inherit;font-size:13px;font-weight:600;padding:7px 13px;border-radius:999px;cursor:pointer}
.chip:active{transform:scale(.96)}
.chip[aria-pressed=true]{background:var(--ink);border-color:var(--ink);color:#fafaf9}
details.job{background:var(--card);border:1px solid var(--line);border-radius:16px;margin-bottom:8px;overflow:hidden}
details.job>summary{list-style:none;cursor:pointer;padding:14px 16px;display:grid;grid-template-columns:1fr auto;gap:10px;align-items:center}
details.job>summary::-webkit-details-marker{display:none}
.pill{font-size:11px;font-weight:700;padding:3px 8px;border-radius:6px;white-space:nowrap}
.r0{background:var(--accent);color:#fff}.r1{background:var(--accent-bg);color:var(--accent)}.r2{background:#f5f5f4;color:var(--sub)}.r3{background:#f5f5f4;color:var(--quiet)}
.rp{background:#f5f5f4;color:var(--quiet);font-weight:600}
.meta{font-size:11.5px;color:var(--quiet);margin-top:5px;font-variant-numeric:tabular-nums}
.tags{display:flex;flex-wrap:wrap;gap:4px;margin-top:7px}
.tag{font-size:11px;font-weight:600;background:#f5f5f4;color:var(--sub);padding:2px 7px;border-radius:6px}
.tag.new{background:var(--accent-bg);color:var(--accent)}
.sc{font-size:20px;font-weight:800;text-align:right;font-variant-numeric:tabular-nums;line-height:1}
.sc small{display:block;font-size:10px;color:var(--quiet);font-weight:600;margin-top:3px}
.body{padding:0 16px 16px;border-top:1px solid var(--line)}
.sec{margin-top:14px}
.sec h3{font-size:12px;font-weight:700;color:var(--quiet);letter-spacing:.02em;margin-bottom:6px}
.sec ul{list-style:none}
.sec li{font-size:13.5px;padding-left:12px;position:relative;margin-bottom:4px}
.sec li::before{content:"";position:absolute;left:0;top:.62em;width:4px;height:4px;border-radius:50%;background:var(--quiet)}
.reason{font-size:13.5px;color:var(--ink);background:#f5f5f4;border-radius:12px;padding:10px 12px;margin-top:14px}
.req{display:grid;grid-template-columns:auto 1fr;gap:4px 10px;padding:9px 0;border-bottom:1px solid #f0efed;font-size:13.5px}
.req:last-child{border-bottom:0}
.st{font-size:11px;font-weight:700;padding:2px 7px;border-radius:6px;height:fit-content;margin-top:1px}
.st.ok{background:var(--ok-bg);color:var(--ok)}.st.mid{background:var(--mid-bg);color:var(--mid)}.st.no{background:var(--no-bg);color:var(--no)}
.req .t{font-weight:600}.req .t i{font-style:normal;font-size:11px;color:var(--quiet);font-weight:600;margin-left:4px}
.req .n{grid-column:2;font-size:12.5px;color:var(--sub)}
.ev{font-size:11px;color:var(--accent);font-weight:600;margin-left:4px}
.steps{display:flex;flex-wrap:wrap;gap:4px;align-items:center;font-size:12.5px}
.steps span{background:#f5f5f4;border-radius:6px;padding:3px 8px}
.steps i{color:var(--quiet);font-style:normal}
.warn li{color:var(--no)}
.go{display:block;text-align:center;margin-top:16px;padding:12px;border-radius:12px;background:var(--ink);color:#fafaf9;font-weight:700;font-size:14px;text-decoration:none}
.go:active{transform:scale(.98)}
.pending{font-size:13px;color:var(--sub);padding:8px 0}
.empty{padding:24px 16px;border:1px dashed var(--line);border-radius:16px;font-size:13px;color:var(--sub)}
footer{font-size:11px;color:var(--quiet);margin-top:30px;line-height:1.6}
.hidden{display:none!important}
"""


def _ul(items, cls=""):
    items = [i for i in (items or []) if i]
    return f'<ul class="{cls}">' + "".join(f"<li>{E(str(i))}</li>" for i in items) + "</ul>" if items else ""


def _detail(j: dict, today: str) -> str:
    a = j.get("analysis")
    is_new = j["first_seen"][:10] == today
    tags = (['<span class="tag new">NEW</span>'] if is_new else []) + [f'<span class="tag">{E(t)}</span>' for t in
            [*j.get("groups", [])[:1], j.get("exp_label"), j.get("employment")] if t]
    meta = " · ".join(x for x in [j["source"], f"마감 {j['deadline']}" if j.get("deadline") else ""] if x)
    if a:
        rec = a.get("recommend", "고민")
        right = f'<div><div class="sc">{a.get("fit_score", 0)}<small>적합도</small></div></div>'
        pill = f'<span class="pill r{REC_ORDER.get(rec, 2)}">{E(rec)}</span>'
    else:
        rec, right, pill = "", '<div><span class="pill rp">분석 대기</span></div>', ""
    data = (f'data-rec="{REC_ORDER.get(rec, 9)}" data-new="{int(is_new)}" data-tier="{j["tier"]}" '
            f'data-fnb="{int("외식·식품 IT" in j.get("groups", []))}"')
    head = f"""<summary><div><div class="company">{E(j['company'])} {pill}</div><div class="title">{E(j['title'])}</div>
<div class="tags">{''.join(tags)}</div><div class="meta">{E(meta)}</div></div>{right}</summary>"""
    if not a:
        body = f'<div class="body"><p class="pending">다음 16시 분석 때 채워져요.</p><a class="go" href="{E(j["url"])}" target="_blank" rel="noopener">공고 원문 보기</a></div>'
        return f'<details class="job" {data}>{head}{body}</details>'

    reqs = "".join(
        f'<div class="req"><span class="st {STATUS_CLS.get(r.get("status"), "mid")}">{E(r.get("status", ""))}</span>'
        f'<div class="t">{E(r.get("req", ""))}<i>{E(r.get("type", ""))}</i></div>'
        f'<div class="n">{E(r.get("note", ""))}{"".join(f"<span class=ev>{E(x)}</span>" for x in r.get("evidence", []))}</div></div>'
        for r in a.get("requirements", []))
    steps = '<i>›</i>'.join(f"<span>{E(s)}</span>" for s in a.get("process", []))
    body = f"""<div class="body">
<div class="reason">{E(a.get('fit_reason', ''))}</div>
<div class="sec"><h3>이 직무가 하는 일</h3>{_ul(a.get('role_summary'))}<p class="meta">{E(a.get('team_context', ''))}</p></div>
<div class="sec"><h3>JD 요건 × 내 경험</h3>{reqs}</div>
<div class="sec"><h3>앞세울 경험</h3>{_ul(a.get('lead_with'))}</div>
<div class="sec"><h3>부족한 점 메우기</h3>{_ul(a.get('gaps_to_cover'))}</div>
<div class="sec"><h3>지원 절차</h3><div class="steps">{steps}</div></div>
<div class="sec"><h3>준비할 자료</h3>{_ul(a.get('materials'))}<p class="meta">{E(a.get('deadline_note', ''))}</p></div>
{f'<div class="sec"><h3>주의</h3>{_ul(a.get("watch_out"), "warn")}</div>' if a.get('watch_out') else ''}
<a class="go" href="{E(j['url'])}" target="_blank" rel="noopener">공고 원문 보기</a>
<p class="meta" style="margin-top:8px">적합도는 경험 DB 기준 추정치예요 (합격률 아님) · 분석 {E(a.get('analyzed_at', ''))}</p>
</div>"""
    return f'<details class="job" {data}>{head}{body}</details>'


def render_page(jobs: list[dict], today: str, run: dict, cfg: dict) -> str:
    main = [j for j in jobs if j["tier"] != "t3"]
    sub = [j for j in jobs if j["tier"] == "t3"]
    if len(main) < cfg.get("t3_only_if_main_below", 5):
        main += sub
    analyzed = sorted([j for j in main if j.get("analysis")], key=lambda j: (REC_ORDER.get(j["analysis"].get("recommend"), 9), -j["analysis"].get("fit_score", 0)))
    waiting = sorted([j for j in main if not j.get("analysis")], key=lambda j: -j["score"])
    new_cnt = sum(j["first_seen"][:10] == today for j in main)

    top = analyzed[:3]
    top_html = "".join(
        f'<a class="topcard" href="#j{i}" onclick="openJob(\'j{i}\')"><div class="score" style="--v:{j["analysis"].get("fit_score", 0)}"><b>{j["analysis"].get("fit_score", 0)}</b></div>'
        f'<div><span class="rank">{n + 1}순위 · {E(j["analysis"].get("recommend", ""))}</span><div class="company">{E(j["company"])}</div>'
        f'<div class="title">{E(j["title"])}</div><div class="why">{E(j["analysis"].get("fit_reason", ""))}</div></div></a>'
        for n, (i, j) in enumerate((analyzed.index(j), j) for j in top)) or '<div class="empty">아직 분석된 공고가 없어요. 16시 분석 후 채워져요.</div>'

    items = "".join(_detail(j, today).replace('<details class="job"', f'<details class="job" id="j{i}"', 1) for i, j in enumerate(analyzed))
    items += "".join(_detail(j, today) for j in waiting)
    src = " · ".join(f"{k} {v}" for k, v in (run.get("raw") or {}).items())
    errs = run.get("errors") or []

    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="robots" content="noindex,nofollow">
<title>Daily Board · {E(today)}</title>{FONT}<style>{CSS}</style></head>
<body><div class="wrap">
<header><div class="date">{E(today)} · 평일 16시 분석 · 다음 날 08:30 알림</div>
<h1>오늘의 추천 <em>{len([j for j in analyzed if j['analysis'].get('recommend') in ('강력추천', '추천')])}건</em></h1>
<p class="lede">열린 공고 {len(main)}건 · 새 공고 {new_cnt}건 · 분석 완료 {len(analyzed)}건</p></header>
<h2>추천 Top 3</h2><div class="top">{top_html}</div>
<nav class="chips" aria-label="필터">
<button class="chip" data-f="all" aria-pressed="true">전체</button>
<button class="chip" data-f="rec" aria-pressed="false">추천 이상</button>
<button class="chip" data-f="new" aria-pressed="false">NEW</button>
<button class="chip" data-f="t1" aria-pressed="false">브랜드·캠페인</button>
<button class="chip" data-f="fnb" aria-pressed="false">외식·식품 IT</button>
</nav>
<h2>전체 공고 <span>{len(main)}</span></h2>
<main>{items}</main>
<footer>수집 {E(src)}{'<br>수집 오류: ' + E(', '.join(errs)) if errs else ''}<br>적합도는 경험 DB와 JD를 비교한 추정치예요. 지원 전 원문을 꼭 확인하세요.</footer>
</div>
<script>
function openJob(id){{const d=document.getElementById(id);if(d)d.open=true}}
document.querySelectorAll('.chip').forEach(b=>b.addEventListener('click',()=>{{
document.querySelectorAll('.chip').forEach(x=>x.setAttribute('aria-pressed',x===b));const f=b.dataset.f;
document.querySelectorAll('details.job').forEach(d=>{{const ok=f==='all'||(f==='rec'&&+d.dataset.rec<=1)||(f==='new'&&d.dataset.new==='1')||(f==='t1'&&d.dataset.tier==='t1')||(f==='fnb'&&d.dataset.fnb==='1');d.classList.toggle('hidden',!ok)}});
}}));
</script></body></html>"""


def encrypt_page(page: str, password: str, today: str) -> str:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    salt, iv, iters = os.urandom(16), os.urandom(12), 250_000
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iters).derive(password.encode())
    ct = AESGCM(key).encrypt(iv, page.encode("utf-8"), None)
    payload = json.dumps({"s": base64.b64encode(salt).decode(), "i": base64.b64encode(iv).decode(),
                          "n": iters, "c": base64.b64encode(ct).decode()})
    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="robots" content="noindex,nofollow">
<meta name="theme-color" content="#fafaf9"><title>Daily Board</title>{FONT}
<style>
*{{box-sizing:border-box;margin:0}}body{{font-family:"Pretendard Variable",Pretendard,-apple-system,sans-serif;background:#fafaf9;color:#1c1917;min-height:100dvh;display:grid;place-items:center;padding:24px}}
form{{width:100%;max-width:340px;display:grid;gap:10px}}h1{{font-size:20px;letter-spacing:-.03em}}p{{font-size:13px;color:#57534e}}
label{{font-size:12px;font-weight:700;color:#57534e;margin-top:8px}}
input{{font:inherit;font-size:16px;padding:13px 14px;border:1px solid #e7e5e4;border-radius:12px;background:#fff}}
input:focus{{outline:2px solid #0f766e;border-color:transparent}}
button{{font:inherit;font-weight:700;font-size:15px;padding:13px;border:0;border-radius:12px;background:#1c1917;color:#fafaf9}}
button:active{{transform:scale(.98)}}.err{{color:#be123c;font-size:12.5px;min-height:1em}}
</style></head><body>
<form id="f"><h1>Daily Board</h1><p>{E(today)} 업데이트 · 한 번 입력하면 이 기기에서 기억해요</p>
<label for="pw">비밀번호</label><input id="pw" type="password" autocomplete="current-password" required>
<button type="submit">열기</button><div class="err" id="err"></div></form>
<script>
const P={payload};
const b64=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
async function open_(pw){{
  const k=await crypto.subtle.importKey('raw',new TextEncoder().encode(pw),'PBKDF2',false,['deriveKey']);
  const key=await crypto.subtle.deriveKey({{name:'PBKDF2',salt:b64(P.s),iterations:P.n,hash:'SHA-256'}},k,{{name:'AES-GCM',length:256}},false,['decrypt']);
  return new TextDecoder().decode(await crypto.subtle.decrypt({{name:'AES-GCM',iv:b64(P.i)}},key,b64(P.c)));
}}
function show(h){{document.open();document.write(h);document.close();}}
const saved=localStorage.getItem('db_pw');
if(saved)open_(saved).then(show).catch(()=>localStorage.removeItem('db_pw'));
document.getElementById('f').addEventListener('submit',async e=>{{e.preventDefault();const pw=document.getElementById('pw').value;
  try{{const h=await open_(pw);localStorage.setItem('db_pw',pw);show(h)}}catch(_){{document.getElementById('err').textContent='비밀번호가 맞지 않아요'}}}});
</script></body></html>"""
