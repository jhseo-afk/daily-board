"""state/jobs.json → docs/index.html (모바일 우선 정적 페이지, GitHub Pages용).

공개 URL에 올라가므로 이름·경력 같은 개인 정보는 넣지 않는다. 검색 노출은 noindex로 막는다.
"""
from __future__ import annotations

import html
import json

TIER_NAME = {"t1": "브랜드·캠페인", "t2": "가까운 직무", "t3": "서브 · 그로스"}


def _card(j: dict, today: str) -> str:
    e = html.escape
    is_new = j["first_seen"][:10] == today
    tags = []
    if j.get("strength"):
        tags.append('<span class="tag tag-strong">강점 · 데이터/콘텐츠</span>')
    tags += [f'<span class="tag">{e(g)}</span>' for g in j.get("groups", [])]
    tags += [f'<span class="tag tag-quiet">{e(t)}</span>' for t in (j.get("exp_label"), j.get("employment"), j.get("location")) if t]
    meta = " · ".join(x for x in (j["source"], f"게시 {j['posted']}" if j.get("posted") else "",
                                  f"마감 {j['deadline']}" if j.get("deadline") else "", f"발견 {j['first_seen'][5:10].replace('-', '.')}") if x)
    flags = f'data-tier="{j["tier"]}" data-new="{int(is_new)}" data-strong="{int(bool(j.get("strength")))}"'
    return f"""<a class="job" href="{e(j['url'])}" target="_blank" rel="noopener" {flags}>
  <div class="job-top"><span class="company">{e(j['company'])}</span>{'<span class="new">NEW</span>' if is_new else ''}</div>
  <div class="title">{e(j['title'])}</div>
  <div class="tags">{''.join(tags)}</div>
  <div class="meta">{e(meta)}</div>
</a>"""


def render_site(jobs: list[dict], today: str, stats: dict, errors: list[str], t3_threshold: int, token_warn: str = "") -> str:
    e = html.escape
    main = [j for j in jobs if j["tier"] != "t3"]
    sub = [j for j in jobs if j["tier"] == "t3"]
    new_cnt = sum(j["first_seen"][:10] == today for j in main)
    t1_cnt = sum(j["tier"] == "t1" for j in main)
    strong_cnt = sum(bool(j.get("strength")) for j in main)

    sections = []
    for tier in ("t1", "t2"):
        rows = [j for j in main if j["tier"] == tier]
        if rows:
            sections.append(f'<section data-section="{tier}"><h2>{TIER_NAME[tier]}<span>{len(rows)}</span></h2>'
                            + "".join(_card(j, today) for j in rows) + "</section>")
    if not main:
        sections.append('<div class="empty"><p class="empty-title">지금 열려 있는 타겟 공고가 없어요</p>'
                        '<p>조건은 config.json의 titles·exclude_title에서 넓힐 수 있어요.</p></div>')
    if sub and len(main) < t3_threshold:
        sections.append(f'<details class="sub"><summary>원하는 직무가 적은 날 · 서브 {len(sub)}건</summary>'
                        + "".join(_card(j, today) for j in sub) + "</details>")

    src = " · ".join(f"{k} {v}" for k, v in stats.items())
    err_html = f'<div class="alert">{"<br>".join(e(x) for x in errors)}</div>' if errors else ""
    warn_html = f'<div class="alert alert-soft">{e(token_warn)}</div>' if token_warn else ""

    return f"""<!DOCTYPE html>
<html lang="ko"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="robots" content="noindex,nofollow">
<meta name="theme-color" content="#fafaf9">
<title>Daily Board · {e(today)}</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<style>
:root{{--bg:#fafaf9;--ink:#1c1917;--sub:#57534e;--quiet:#a8a29e;--line:#e7e5e4;--card:#fff;--accent:#0f766e;--accent-bg:#ecfdf5}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Pretendard Variable",Pretendard,-apple-system,sans-serif;background:var(--bg);color:var(--ink);-webkit-font-smoothing:antialiased;
  padding:env(safe-area-inset-top) 0 calc(32px + env(safe-area-inset-bottom))}}
.wrap{{max-width:560px;margin:0 auto;padding:0 16px}}
header{{padding:28px 0 18px}}
.date{{font-size:13px;color:var(--quiet);letter-spacing:.02em;font-variant-numeric:tabular-nums}}
h1{{font-size:24px;font-weight:700;letter-spacing:-.03em;line-height:1.3;margin-top:6px}}
h1 em{{font-style:normal;color:var(--accent)}}
.summary{{display:grid;grid-template-columns:repeat(3,1fr);gap:1px;background:var(--line);border:1px solid var(--line);border-radius:14px;overflow:hidden;margin-top:18px}}
.summary div{{background:var(--card);padding:12px 14px}}
.summary b{{display:block;font-size:20px;font-weight:700;font-variant-numeric:tabular-nums;letter-spacing:-.02em}}
.summary span{{font-size:12px;color:var(--sub)}}
.chips{{position:sticky;top:0;z-index:5;background:color-mix(in srgb,var(--bg) 92%,transparent);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);
  display:flex;gap:6px;overflow-x:auto;padding:10px 16px;margin:0 -16px;scrollbar-width:none}}
.chips::-webkit-scrollbar{{display:none}}
.chip{{flex:none;border:1px solid var(--line);background:var(--card);color:var(--sub);font:inherit;font-size:13px;font-weight:600;padding:7px 13px;border-radius:999px;cursor:pointer;transition:transform .15s cubic-bezier(.16,1,.3,1)}}
.chip:active{{transform:scale(.96)}}
.chip[aria-pressed=true]{{background:var(--ink);border-color:var(--ink);color:#fafaf9}}
section{{margin-top:22px}}
h2{{font-size:13px;font-weight:700;color:var(--sub);display:flex;align-items:center;gap:6px;margin-bottom:8px}}
h2 span{{font-variant-numeric:tabular-nums;color:var(--quiet);font-weight:600}}
.job{{display:block;text-decoration:none;color:inherit;background:var(--card);border:1px solid var(--line);border-radius:16px;padding:15px 16px;margin-bottom:8px;
  transition:transform .2s cubic-bezier(.16,1,.3,1);animation:rise .45s cubic-bezier(.16,1,.3,1) both}}
.job:active{{transform:scale(.985)}}
@keyframes rise{{from{{opacity:0;transform:translateY(6px)}}}}
.job-top{{display:flex;align-items:center;justify-content:space-between;gap:8px}}
.company{{font-size:13px;font-weight:600;color:var(--accent)}}
.new{{font-size:10px;font-weight:800;letter-spacing:.06em;color:var(--accent);background:var(--accent-bg);padding:3px 7px;border-radius:6px}}
.title{{font-size:16px;font-weight:700;letter-spacing:-.02em;line-height:1.4;margin-top:4px}}
.tags{{display:flex;flex-wrap:wrap;gap:4px;margin-top:9px}}
.tag{{font-size:11.5px;font-weight:600;color:var(--ink);background:#f5f5f4;padding:3px 8px;border-radius:6px}}
.tag-quiet{{color:var(--sub);font-weight:500}}
.tag-strong{{color:var(--accent);background:var(--accent-bg)}}
.meta{{font-size:11.5px;color:var(--quiet);margin-top:8px;font-variant-numeric:tabular-nums}}
.sub{{margin-top:22px}}
.sub summary{{font-size:13px;font-weight:700;color:var(--sub);padding:10px 0;cursor:pointer;list-style:none}}
.sub summary::after{{content:" +";color:var(--quiet)}}
.sub[open] summary::after{{content:" −"}}
.empty{{text-align:left;padding:28px 18px;border:1px dashed var(--line);border-radius:16px;margin-top:22px;color:var(--sub);font-size:13px;line-height:1.6}}
.empty-title{{font-size:15px;font-weight:700;color:var(--ink);margin-bottom:4px}}
.alert{{font-size:12px;line-height:1.5;color:#b91c1c;background:#fef2f2;border-radius:12px;padding:10px 12px;margin-top:14px}}
.alert-soft{{color:#92400e;background:#fffbeb}}
footer{{font-size:11px;color:var(--quiet);margin-top:28px;line-height:1.6}}
.hidden{{display:none}}
</style></head>
<body><div class="wrap">
<header>
  <div class="date">{e(today)} · 평일 08:30 갱신</div>
  <h1>오늘 새 공고 <em>{new_cnt}건</em></h1>
  <div class="summary">
    <div><b>{len(main)}</b><span>열린 공고</span></div>
    <div><b>{t1_cnt}</b><span>브랜드·캠페인</span></div>
    <div><b>{strong_cnt}</b><span>강점 매칭</span></div>
  </div>
  {err_html}{warn_html}
</header>
<nav class="chips" aria-label="필터">
  <button class="chip" data-f="all" aria-pressed="true">전체</button>
  <button class="chip" data-f="new" aria-pressed="false">NEW</button>
  <button class="chip" data-f="t1" aria-pressed="false">브랜드·캠페인</button>
  <button class="chip" data-f="t2" aria-pressed="false">가까운 직무</button>
  <button class="chip" data-f="strong" aria-pressed="false">강점</button>
</nav>
<main>{''.join(sections)}</main>
<footer>수집 {e(src)}<br>공고는 각 채용 페이지 기준이며, 마감 여부는 원문에서 확인하세요.</footer>
</div>
<script>
document.querySelectorAll('.job').forEach((el,i)=>el.style.animationDelay=Math.min(i,12)*30+'ms');
document.querySelectorAll('.chip').forEach(btn=>btn.addEventListener('click',()=>{{
  document.querySelectorAll('.chip').forEach(b=>b.setAttribute('aria-pressed',b===btn));
  const f=btn.dataset.f;
  document.querySelectorAll('main .job').forEach(el=>{{
    const ok=f==='all'||(f==='new'&&el.dataset.new==='1')||(f==='strong'&&el.dataset.strong==='1')||el.dataset.tier===f;
    el.classList.toggle('hidden',!ok);
  }});
  document.querySelectorAll('main section').forEach(s=>s.classList.toggle('hidden',!s.querySelector('.job:not(.hidden)')));
}}));
</script>
</body></html>"""


if __name__ == "__main__":
    import sys
    data = json.loads(open(sys.argv[1], encoding="utf-8").read())
    print(render_site(list(data.values()), sys.argv[2], {}, [], 5))
