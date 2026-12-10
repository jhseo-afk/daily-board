"""채용공고 데일리 봇 — 타겟 직무 새 공고를 모아 모바일 페이지(docs/index.html)와 요약을 만든다.

사용법:
  python job_bot.py             # 수집·필터 → state/jobs.json, state/last_run.json, docs/index.html
  python job_bot.py --dry-run   # state 저장 안 함 (테스트용)
  python job_bot.py --send      # + 이메일 다이제스트 발송 (선택, GMAIL_USER / GMAIL_APP_PASSWORD 필요)

stdlib만 사용 (설치 불필요). 키/비밀번호는 환경변수(사용자 레지스트리 포함)에서만 읽는다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import smtplib
import sys
import time
import urllib.parse
import urllib.request
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

BASE = Path(__file__).resolve().parent
KST = dt.timezone(dt.timedelta(hours=9))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) job-digest-bot/1.0"


# ---------------------------------------------------------------- utils
def env(name: str) -> str:
    v = os.environ.get(name, "")
    if v or sys.platform != "win32":
        return v
    try:  # 새로 등록한 사용자 환경변수는 앱 재시작 전엔 안 보이므로 레지스트리에서 읽는다
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return ""


def http_get(url: str, headers: dict | None = None, timeout: int = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def clean(s: str) -> str:
    return "".join(ch for ch in (s or "") if not 0xD800 <= ord(ch) <= 0xDFFF).strip()


def kw_match(text: str, kws: list[str]) -> str | None:
    t = text.lower()
    for kw in kws:
        k = kw.lower()
        if re.fullmatch(r"[a-z0-9 .+/&-]+", k.strip()):
            if re.search(r"(?<![a-z0-9])" + re.escape(k.strip()) + r"(?![a-z0-9])", t):
                return kw
        elif k in t:
            return kw
    return None


# ---------------------------------------------------------------- sources
def _find_key(o, key):
    if isinstance(o, dict):
        if key in o:
            return o[key]
        o = list(o.values())
    if isinstance(o, list):
        for v in o:
            r = _find_key(v, key)
            if r is not None:
                return r
    return None


def fetch_toss(cfg: dict) -> list[dict]:
    cats = set(cfg.get("categories", []))
    groups = []
    for cat in (cats or {""}):
        url = "https://toss.im/career/jobs" + (f"?job_category={cat}" if cat else "")
        raw = http_get(url)
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', raw, re.S)
        if not m:
            raise RuntimeError("toss: __NEXT_DATA__ not found (page structure changed)")
        found = _find_key(json.loads(m.group(1)), "listing")
        if not found or "groups" not in found:
            raise RuntimeError("toss: job listing not found (page structure changed)")
        groups += found["groups"]
    out, seen_ids = [], set()
    for g in groups:
        for p in g.get("positions", []):
            if (cats and p.get("category") not in cats) or p["id"] in seen_ids:
                continue
            seen_ids.add(p["id"])
            company = p.get("company", "토스")
            out.append({
                "uid": f"toss:{p['id']}",
                "source": "토스 채용",
                "company": company,
                "title": clean(p.get("title", "")),
                "url": "https://toss.im/career/job-detail?" + urllib.parse.urlencode({"job_id": p["id"], "company": company}),
                "employment": p.get("employment", ""),
                "location": "",
                "exp": None,
                "exp_label": "연차 미표기",
                "posted": "",
                "deadline": "상시" if not p.get("hasClosingDate") else "마감일 있음",
                "extra": ", ".join(p.get("keywords", [])),
            })
    return out


def fetch_greenhouse(cfg: dict) -> list[dict]:
    out = []
    for board, company in cfg.get("boards", {}).items():
        d = json.loads(http_get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs"))
        for j in d.get("jobs", []):
            out.append({
                "uid": f"gh:{board}:{j['id']}",
                "source": "Greenhouse",
                "company": company,
                "title": clean(j.get("title", "")),
                "url": j.get("absolute_url", ""),
                "employment": "",
                "location": (j.get("location") or {}).get("name", ""),
                "exp": None,
                "exp_label": "연차 미표기",
                "posted": (j.get("first_published") or "")[:10],
                "deadline": (j.get("application_deadline") or "")[:10] or "상시",
                "extra": "",
            })
    return out


def fetch_saramin(cfg: dict) -> list[dict]:
    key = env("SARAMIN_ACCESS_KEY")
    if not key:
        print("[saramin] SARAMIN_ACCESS_KEY 없음 → 건너뜀", file=sys.stderr)
        return []
    since = int(time.time()) - int(cfg.get("published_days", 14)) * 86400
    base = {"access-key": key, "count": cfg.get("count", 110), "sr": "directhire",
            "published_min": since, "fields": "posting-date expiration-date", "sort": "pd"}
    queries = [{"job_cd": cfg["job_cd"]}] + [{"keywords": k} for k in cfg.get("keywords", [])]
    out, seen = [], set()
    for q in queries:
        url = "https://oapi.saramin.co.kr/job-search?" + urllib.parse.urlencode({**base, **q})
        d = json.loads(http_get(url, {"Accept": "application/json"}))
        if "jobs" not in d:
            raise RuntimeError(f"saramin error: {d}")
        for j in d["jobs"].get("job", []):
            if j["id"] in seen:
                continue
            seen.add(j["id"])
            pos = j.get("position", {})
            ex = pos.get("experience-level", {})
            out.append({
                "uid": f"saramin:{j['id']}",
                "source": "사람인",
                "company": clean(j.get("company", {}).get("detail", {}).get("name", "")),
                "title": clean(pos.get("title", "")),
                "url": j.get("url", ""),
                "employment": pos.get("job-type", {}).get("name", ""),
                "location": pos.get("location", {}).get("name", "").replace("&gt;", ">"),
                "exp": {"code": int(ex.get("code", 0)), "min": int(ex.get("min", 0) or 0), "max": int(ex.get("max", 0) or 0)},
                "exp_label": ex.get("name", ""),
                "posted": (j.get("posting-date") or "")[:10],
                "deadline": (j.get("expiration-date") or "")[:10] if str(j.get("close-type", {}).get("code")) == "1" else j.get("close-type", {}).get("name", ""),
                "extra": j.get("keyword", ""),
            })
    return out


SOURCES = {"toss": fetch_toss, "greenhouse": fetch_greenhouse, "saramin": fetch_saramin}


# ---------------------------------------------------------------- filter
def classify(job: dict, cfg: dict) -> dict | None:
    title = job["title"]
    if kw_match(title, cfg["exclude_title"]):
        return None
    t = cfg["titles"]
    tier, hit = None, None
    for name in ("t1", "t3", "t2"):  # 'Marketing Manager (Growth)' 는 T3(A형)로 가도록 t3를 t2보다 먼저
        hit = kw_match(title, t[name])
        if hit:
            tier = name
            break
    if not tier and job["source"] == "사람인":  # 사람인은 직무코드로 이미 걸렀으므로 키워드 필드도 본다
        hit = kw_match(job.get("extra", ""), t["t1"])
        tier = "t1" if hit else ("t2" if kw_match(job.get("extra", ""), t["t2"]) else None)
    if not tier:
        return None
    ex = job.get("exp")
    if ex:
        cy = cfg["career_years"]
        if ex["code"] == 1:  # 신입 전용
            return None
        if ex["code"] in (2, 3) and ex["min"] > cy["min_allowed_max"]:
            return None
        if ex["code"] in (2, 3) and ex["max"] and ex["max"] < cy["max_at_least"]:
            return None
    groups = [g for g, names in cfg["company_groups"].items() if kw_match(job["company"], names)]
    strength = bool(kw_match(title + " " + job.get("extra", ""), cfg.get("strength_keywords", []))) and tier != "t3"
    score = {"t1": 100, "t2": 50, "t3": 10}[tier] + (20 if groups else 0) + (15 if strength else 0)
    return {**job, "tier": tier, "hit": hit, "groups": groups, "score": score, "strength": strength}


# ---------------------------------------------------------------- render / send
TIER_LABEL = {"t1": "B와 같은 직무 (브랜드·캠페인)", "t2": "가까운 직무 (마케팅 매니저·콘텐츠·커뮤니케이션)", "t3": "서브: 그로스·퍼포먼스 (원하는 직무가 적은 날만)"}


def render(jobs: list[dict], stats: dict, today: str) -> str:
    e = html.escape
    parts = [f"""<div style="font-family:'Apple SD Gothic Neo','Malgun Gothic',sans-serif;max-width:680px;margin:0 auto;color:#191f28">
<h2 style="font-size:20px;margin:0 0 4px">채용공고 다이제스트 · {e(today)}</h2>
<p style="color:#6b7684;font-size:13px;margin:0 0 20px">새 공고 {len(jobs)}건 · 기준: 토스플레이스 Brand Manager형 · 총 경력 약 2.5년<br>
수집: {e(' / '.join(f'{k} {v}' for k, v in stats.items()))}</p>"""]
    if not jobs:
        parts.append('<p style="font-size:14px">오늘은 조건에 맞는 새 공고가 없어요.</p>')
    for tier in ("t1", "t2", "t3"):
        rows = [j for j in jobs if j["tier"] == tier]
        if not rows:
            continue
        parts.append(f'<h3 style="font-size:15px;margin:24px 0 8px;border-bottom:2px solid #191f28;padding-bottom:4px">{e(TIER_LABEL[tier])} · {len(rows)}건</h3>')
        for j in rows:
            tags = [*(["★ 강점: 데이터·콘텐츠"] if j.get("strength") else []), *j["groups"], j["exp_label"], j["employment"], j["location"]]
            tag_html = "".join(f'<span style="display:inline-block;background:#f2f4f6;border-radius:4px;padding:1px 6px;margin:2px 4px 0 0;font-size:11px;color:#4e5968">{e(t)}</span>' for t in tags if t)
            meta = " · ".join(x for x in [j["source"], f"게시 {j['posted']}" if j["posted"] else "", f"마감 {j['deadline']}" if j["deadline"] else ""] if x)
            parts.append(f"""<div style="padding:10px 0;border-bottom:1px solid #e5e8eb">
<div style="font-size:12px;color:#3182f6;font-weight:600">{e(j['company'])}</div>
<a href="{e(j['url'])}" style="font-size:15px;color:#191f28;font-weight:600;text-decoration:none">{e(j['title'])}</a>
<div>{tag_html}</div>
<div style="font-size:11px;color:#8b95a1;margin-top:3px">{e(meta)} · 매칭 "{e(j['hit'] or '')}"</div></div>""")
    parts.append('<p style="font-size:11px;color:#b0b8c1;margin-top:24px">조건 수정: 커리어_2026/job_bot/config.json · 키워드 정의: target_keywords.md</p></div>')
    return "\n".join(parts)


def send_mail(subject: str, body_html: str, to: str) -> None:
    user, pw = env("GMAIL_USER"), env("GMAIL_APP_PASSWORD")
    if not (user and pw):
        raise SystemExit("GMAIL_USER / GMAIL_APP_PASSWORD 환경변수가 없어 발송하지 않았어요.")
    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = subject, user, to or user
    msg.attach(MIMEText(body_html, "html", "utf-8"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(user, pw)
        s.sendmail(user, [to or user], msg.as_string())


# ---------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--send", action="store_true", help="이메일 다이제스트도 발송 (선택)")
    ap.add_argument("--dry-run", action="store_true", help="state 저장 안 함")
    args = ap.parse_args()

    cfg = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
    store_path = BASE / "state" / "jobs.json"
    store = json.loads(store_path.read_text(encoding="utf-8")) if store_path.exists() else {}

    raw, stats, errors = [], {}, []
    for name, fn in SOURCES.items():
        scfg = cfg["sources"].get(name, {})
        if not scfg.get("enabled"):
            continue
        try:
            got = fn(scfg)
            raw += got
            stats[name] = len(got)
        except Exception as ex:  # 한 소스가 깨져도 나머지는 진행
            stats[name] = "실패"
            errors.append(f"{name}: {ex}")
    failed_prefixes = tuple({"toss": "toss:", "greenhouse": "gh:", "saramin": "saramin:"}[k] for k, v in stats.items() if v == "실패")

    now = dt.datetime.now(KST)
    now_s, today = now.isoformat(timespec="seconds"), now.strftime("%Y-%m-%d")
    matched = [c for c in (classify(j, cfg) for j in raw) if c]
    new = []
    for j in matched:
        prev = store.get(j["uid"])
        if prev is None:
            new.append(j)
        store[j["uid"]] = {**j, "first_seen": prev["first_seen"] if prev else now_s, "last_seen": now_s}
    # 열린 공고 = 이번에 다시 보인 것 + 이번에 수집 실패한 소스의 기존 공고(실패했다고 지우지 않음)
    open_jobs = [v for k, v in store.items() if v["last_seen"] == now_s or (failed_prefixes and k.startswith(failed_prefixes))]
    open_jobs.sort(key=lambda j: (j["first_seen"][:10] != today, -j["score"], j["company"], j["title"]))
    # 30일 넘게 안 보인 공고는 정리
    cutoff = (now - dt.timedelta(days=30)).isoformat()
    store = {k: v for k, v in store.items() if v["last_seen"] >= cutoff}

    from render_site import render_site
    token_warn = env("KAKAO_TOKEN_WARN")
    site_dir = BASE / "docs"
    site_dir.mkdir(exist_ok=True)
    (site_dir / "index.html").write_text(
        render_site(open_jobs, today, stats, errors, cfg.get("t3_only_if_main_below", 5), token_warn), encoding="utf-8")

    main_new = [j for j in new if j["tier"] != "t3"]
    main_open = sum(j["tier"] != "t3" for j in open_jobs)
    if main_open < cfg.get("t3_only_if_main_below", 5):
        main_new += [j for j in new if j["tier"] == "t3"]
    main_new.sort(key=lambda j: -j["score"])
    summary = {"date": today, "raw": stats, "matched": len(matched), "open": len(open_jobs), "new": len(main_new),
               "new_t1": sum(j["tier"] == "t1" for j in main_new),
               "new_titles": [f"{j['company']} {j['title']}" for j in main_new[:5]], "errors": errors}
    print(json.dumps(summary, ensure_ascii=False))

    if args.send and main_new:
        send_mail(f"{cfg.get('mail_subject_prefix', '[공고봇]')} {today} 새 공고 {len(main_new)}건",
                  render(main_new, stats, today), cfg.get("mail_to", ""))
    if not args.dry_run:
        (BASE / "state").mkdir(exist_ok=True)
        store_path.write_text(json.dumps(store, ensure_ascii=False, indent=0), encoding="utf-8")
        (BASE / "state" / "last_run.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
