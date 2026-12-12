"""Daily Board — 타겟 공고 수집 → (Claude가 경험 DB로 분석) → 비밀번호 페이지 → GitHub Pages.

  python job_bot.py collect   # 공고 수집·필터 → state/jobs.json, 새 공고 JD 본문 → state/jd/, 분석 대기 → state/pending.json
  python job_bot.py profile   # 경험 DB(xlsx) → private/profile.md (분석용, 로컬 전용)
  python job_bot.py build     # jobs + private/analysis → 암호화 페이지 docs/index.html, state/last_run.json (카톡 요약)
  python job_bot.py publish   # docs, state(공개 가능한 것만) 커밋·푸시

private/ 와 state/jd/ 는 git에 올리지 않는다. 비밀번호는 환경변수 DAILY_BOARD_PASSWORD (사용자 레지스트리 포함).
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE, PRIVATE = BASE / "state", BASE / "private"
KST = dt.timezone(dt.timedelta(hours=9))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"
EXP_DB = BASE.parent / "career_experience_db_v1.xlsx"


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


def next_data(page: str) -> dict:
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if not m:
        raise RuntimeError("__NEXT_DATA__ not found (page structure changed)")
    return json.loads(m.group(1))


def find_key(o, key):
    if isinstance(o, dict):
        if key in o:
            return o[key]
        o = list(o.values())
    if isinstance(o, list):
        for v in o:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def clean(s: str) -> str:
    return "".join(ch for ch in (s or "") if not 0xD800 <= ord(ch) <= 0xDFFF).strip()


def html_to_text(s: str) -> str:
    s = re.sub(r"<(br|/p|/li|/h\d|/div)[^>]*>", "\n", s or "", flags=re.I)
    s = re.sub(r"<li[^>]*>", "- ", s, flags=re.I)
    s = html.unescape(re.sub(r"<[^>]+>", "", s))
    return clean(re.sub(r"\n\s*\n+", "\n", s))


def kw_match(text: str, kws: list[str]) -> str | None:
    t = (text or "").lower()
    for kw in kws:
        k = kw.lower().strip()
        if re.fullmatch(r"[a-z0-9 .+/&-]+", k):
            if re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", t):
                return kw
        elif k in t:
            return kw
    return None


def safe(uid: str) -> str:
    import hashlib
    return re.sub(r"[^A-Za-z0-9_-]+", "_", uid).strip("_") + "_" + hashlib.md5(uid.encode()).hexdigest()[:6]


def job(uid, source, company, title, url, *, employment="", location="", exp=None, exp_label="연차 미표기",
        posted="", deadline="", extra="", detail=None) -> dict:
    return {"uid": uid, "source": source, "company": clean(company), "title": clean(title), "url": url,
            "employment": employment, "location": location, "exp": exp, "exp_label": exp_label,
            "posted": posted, "deadline": deadline, "extra": extra, "detail": detail}


def exp_obj(code: int, mn: int, mx: int) -> dict:
    return {"code": code, "min": max(mn, 0), "max": max(mx, 0)}


def exp_text(e: dict | None) -> str:
    if not e:
        return "연차 미표기"
    if e["code"] == 1:
        return "신입"
    if e["code"] == 0:
        return "경력무관"
    if e["min"] and e["max"]:
        return f"경력 {e['min']}~{e['max']}년"
    if e["min"]:
        return f"경력 {e['min']}년+"
    return "경력" + (f" ~{e['max']}년" if e["max"] else "")


# ---------------------------------------------------------------- sources (목록)
def fetch_toss(cfg: dict) -> list[dict]:
    out, seen = [], set()
    for cat in cfg.get("categories", ["marketing"]):
        groups = find_key(next_data(http_get(f"https://toss.im/career/jobs?job_category={cat}")), "listing")["groups"]
        for g in groups:
            for p in g.get("positions", []):
                if p["id"] in seen or p.get("category") != cat:
                    continue
                seen.add(p["id"])
                company = p.get("company", "토스")
                q = urllib.parse.urlencode({"job_id": g["id"], "sub_position_id": p["id"], "company": company})
                out.append(job(f"toss:{p['id']}", "토스 채용", company, p.get("title", ""),
                               f"https://toss.im/career/job-detail?{q}", employment=p.get("employment", ""),
                               deadline="상시" if not p.get("hasClosingDate") else "마감일 있음",
                               extra=", ".join(p.get("keywords", [])), detail={"kind": "toss", "url": f"https://toss.im/career/job-detail?{q}"}))
    return out


def fetch_greenhouse(cfg: dict) -> list[dict]:
    out = []
    for board, company in cfg.get("boards", {}).items():
        for j in json.loads(http_get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs"))["jobs"]:
            out.append(job(f"gh:{board}:{j['id']}", "Greenhouse", company, j["title"], j["absolute_url"],
                           location=(j.get("location") or {}).get("name", ""), posted=(j.get("first_published") or "")[:10],
                           deadline=(j.get("application_deadline") or "")[:10] or "상시",
                           detail={"kind": "greenhouse", "url": f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{j['id']}"}))
    return out


def fetch_lever(cfg: dict) -> list[dict]:
    out = []
    for slug, company in cfg.get("boards", {}).items():
        for j in json.loads(http_get(f"https://api.lever.co/v0/postings/{slug}?mode=json")):
            c = j.get("categories", {})
            body = "\n".join([j.get("descriptionPlain", "")] + [f"# {l['text']}\n" + html_to_text(l.get("content", "")) for l in j.get("lists", [])]
                             + [j.get("additionalPlain", "")])
            out.append(job(f"lever:{slug}:{j['id']}", "Lever", company, j["text"], j["hostedUrl"],
                           employment=c.get("commitment", ""), location=c.get("location", ""),
                           posted=dt.datetime.fromtimestamp(j.get("createdAt", 0) / 1000, KST).strftime("%Y-%m-%d"),
                           deadline="상시", extra=c.get("team", ""), detail={"kind": "inline", "text": body}))
    return out


def fetch_woowahan(cfg: dict) -> list[dict]:
    d = json.loads(http_get("https://career.woowahan.com/w1/recruits?page=0&size=200"))["data"]["list"]
    out = []
    for r in d:
        mn, mx = r.get("careerRestrictionMinYears", -1), r.get("careerRestrictionMaxYears", -1)
        e = exp_obj(2, mn, mx) if mn >= 0 else None
        end = (r.get("recruitEndDate") or "")[:10]
        out.append(job(f"woowa:{r['recruitNumber']}", "배민 채용", "우아한형제들(배민)", r["recruitName"],
                       f"https://career.woowahan.com/recruitment/{r['recruitNumber']}/detail",
                       exp=e, exp_label=exp_text(e) if e else "연차 미표기", posted=(r.get("recruitOpenDate") or "")[:10],
                       deadline="상시" if end.startswith("9999") else end, extra=r.get("recruitSubTitle") or "",
                       detail={"kind": "woowahan", "url": f"https://career.woowahan.com/w1/recruits/{r['recruitNumber']}"}))
    return out


def _greeting_openings(base: str) -> list[dict]:
    for path in ("/ko/home", "/ko/career", "/ko", "/ko/careers", "/ko/main"):
        try:
            data = next_data(http_get(base + path))
        except Exception:
            continue
        found = []

        def walk(o):
            if isinstance(o, dict):
                if "openingId" in o and "title" in o:
                    found.append(o)
                    return
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(data)
        if found:
            return found
    raise RuntimeError(f"greeting openings not found: {base}")


def fetch_greeting(cfg: dict) -> list[dict]:
    out, errs = [], []
    for company, base in cfg.get("sites", {}).items():
        try:
            ops = _greeting_openings(base.rstrip("/"))
        except Exception as ex:
            errs.append(f"{company}: {ex}")
            continue
        seen = set()
        for o in ops:
            if o["openingId"] in seen:
                continue
            seen.add(o["openingId"])
            pos = ((o.get("openingJobPosition") or {}).get("openingJobPositions") or [{}])[0]
            car = pos.get("jobPositionCareer") or {}
            ct = car.get("careerType")
            e = None
            if ct == "NEWCOMER":
                e = exp_obj(1, 0, 0)
            elif ct == "EXPERIENCED":
                e = exp_obj(2, car.get("careerFrom") or 0, car.get("careerTo") or 0)
            elif ct:
                e = exp_obj(0, 0, 0)
            place = (pos.get("workspacePlace") or {}).get("location", "")
            emp = {"FULL_TIME_WORKER": "정규직", "CONTRACT_WORKER": "계약직", "INTERN": "인턴"}.get((pos.get("jobPositionEmployment") or {}).get("employmentType"), "")
            url = f"{base.rstrip('/')}/ko/o/{o['openingId']}"
            out.append(job(f"greeting:{company}:{o['openingId']}", "그리팅", company, o["title"], url, employment=emp,
                           location=place, exp=e, exp_label=exp_text(e), posted=(o.get("openDate") or "")[:10],
                           deadline=(o.get("dueDate") or "")[:10] or "상시", detail={"kind": "greeting", "url": url}))
    if errs and not out:
        raise RuntimeError("; ".join(errs))
    if errs:
        print("[greeting] " + "; ".join(errs), file=sys.stderr)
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
        d = json.loads(http_get("https://oapi.saramin.co.kr/job-search?" + urllib.parse.urlencode({**base, **q}),
                                {"Accept": "application/json"}))
        if "jobs" not in d:
            raise RuntimeError(f"saramin error: {d}")
        for j in d["jobs"].get("job", []):
            if j["id"] in seen:
                continue
            seen.add(j["id"])
            pos, ex = j.get("position", {}), j.get("position", {}).get("experience-level", {})
            ct = j.get("close-type", {})
            out.append(job(f"saramin:{j['id']}", "사람인", j.get("company", {}).get("detail", {}).get("name", ""),
                           pos.get("title", ""), j.get("url", ""), employment=pos.get("job-type", {}).get("name", ""),
                           location=pos.get("location", {}).get("name", "").replace("&gt;", ">"),
                           exp=exp_obj(int(ex.get("code", 0)), int(ex.get("min", 0) or 0), int(ex.get("max", 0) or 0)),
                           exp_label=ex.get("name", ""), posted=(j.get("posting-date") or "")[:10],
                           deadline=(j.get("expiration-date") or "")[:10] if str(ct.get("code")) == "1" else ct.get("name", ""),
                           extra=j.get("keyword", ""), detail=None))
    return out


SOURCES = {"toss": fetch_toss, "greenhouse": fetch_greenhouse, "lever": fetch_lever, "woowahan": fetch_woowahan,
           "greeting": fetch_greeting, "saramin": fetch_saramin}
UID_PREFIX = {"toss": "toss:", "greenhouse": "gh:", "lever": "lever:", "woowahan": "woowa:", "greeting": "greeting:", "saramin": "saramin:"}


# ---------------------------------------------------------------- JD 본문
def fetch_jd(j: dict) -> str:
    d = j.get("detail") or {}
    kind = d.get("kind")
    if kind == "inline":
        return d["text"]
    if kind == "toss":
        return clean(find_key(next_data(http_get(d["url"])), "initialJob")["job"]["description"])
    if kind == "greenhouse":
        return html_to_text(html.unescape(json.loads(http_get(d["url"])).get("content", "")))
    if kind == "woowahan":
        w = json.loads(http_get(d["url"]))["data"]
        return html_to_text(w.get("recruitContents") or "")
    if kind == "greeting":
        info = find_key(next_data(http_get(d["url"])), "openingsInfo") or {}
        return html_to_text(info.get("detail", ""))
    return ""


# ---------------------------------------------------------------- filter
def classify(j: dict, cfg: dict) -> dict | None:
    title = j["title"]
    if kw_match(title, cfg["exclude_title"]):
        return None
    t = cfg["titles"]
    tier = hit = None
    for name in ("t1", "t3", "t2"):  # 'Marketing Manager (Growth)'는 T3(A형)로 가도록 t3를 t2보다 먼저
        hit = kw_match(title, t[name])
        if hit:
            tier = name
            break
    if not tier and j["source"] == "사람인":  # 사람인은 직무코드로 이미 걸렀으므로 키워드 필드도 본다
        hit = kw_match(j.get("extra", ""), t["t1"]) or kw_match(j.get("extra", ""), t["t2"])
        tier = "t2" if hit else None
    if not tier:
        return None
    ex = j.get("exp")
    if ex:
        cy = cfg["career_years"]
        if ex["code"] == 1:  # 신입 전용
            return None
        if ex["code"] in (2, 3) and ex["min"] > cy["min_allowed_max"]:
            return None
        if ex["code"] in (2, 3) and ex["max"] and ex["max"] < cy["max_at_least"]:
            return None
    groups = [g for g, names in cfg["company_groups"].items() if kw_match(j["company"], names)]
    if tier == "t1" and any(g in cfg.get("downgrade_groups", []) for g in groups):
        tier = "t2"  # 식품 대기업 브랜드매니저 = 가까운 직무
    bonus = sum(cfg.get("group_bonus", {}).get(g, 10) for g in groups[:1])
    strength = bool(kw_match(title + " " + j.get("extra", ""), cfg.get("strength_keywords", []))) and tier != "t3"
    score = {"t1": 100, "t2": 50, "t3": 10}[tier] + bonus + (15 if strength else 0)
    return {**j, "tier": tier, "hit": hit, "groups": groups, "score": score, "strength": strength}


# ---------------------------------------------------------------- commands
def load(p: Path, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def cmd_collect(cfg: dict) -> None:
    store = load(STATE / "jobs.json", {})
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
    failed = tuple(UID_PREFIX[k] for k, v in stats.items() if v == "실패")

    now = dt.datetime.now(KST)
    now_s = now.isoformat(timespec="seconds")
    matched = [c for c in (classify(j, cfg) for j in raw) if c]
    new_uids = []
    for j in matched:
        prev = store.get(j["uid"])
        if prev is None:
            new_uids.append(j["uid"])
        store[j["uid"]] = {**j, "first_seen": prev["first_seen"] if prev else now_s, "last_seen": now_s}
    for k, v in store.items():  # 수집 실패한 소스의 기존 공고는 닫힌 걸로 보지 않음
        if failed and k.startswith(failed):
            v["last_seen"] = now_s
    cutoff = (now - dt.timedelta(days=30)).isoformat()
    store = {k: v for k, v in store.items() if v["last_seen"] >= cutoff}

    # 분석 안 된 열린 공고 → JD 본문 받고 pending
    analysis_dir = PRIVATE / "analysis"
    pending = []
    for uid, j in store.items():
        if j["last_seen"] != now_s or (analysis_dir / f"{safe(uid)}.json").exists():
            continue
        jd_path = STATE / "jd" / f"{safe(uid)}.txt"
        if not jd_path.exists():
            try:
                text = fetch_jd(j)
            except Exception as ex:
                text = ""
                errors.append(f"JD {uid}: {ex}")
            jd_path.parent.mkdir(parents=True, exist_ok=True)
            jd_path.write_text(text or "(JD 본문 없음 — 제목·키워드·링크로만 판단)", encoding="utf-8")
        pending.append({"uid": uid, "file": f"{safe(uid)}.json", "company": j["company"], "title": j["title"],
                        "tier": j["tier"], "url": j["url"], "exp_label": j["exp_label"], "deadline": j["deadline"],
                        "jd_path": str(jd_path)})
    save(STATE / "jobs.json", store)
    save(STATE / "pending.json", pending)
    save(STATE / "collect_run.json", {"at": now_s, "raw": stats, "matched": len(matched), "new": new_uids, "errors": errors})
    print(json.dumps({"raw": stats, "matched": len(matched), "new": len(new_uids), "pending_analysis": len(pending),
                      "errors": errors}, ensure_ascii=False))


def cmd_profile() -> None:
    import openpyxl
    wb = openpyxl.load_workbook(EXP_DB, read_only=True, data_only=True)
    lines = ["# 경험 프로필 (경험 DB에서 자동 생성 — 분석용, 로컬 전용)", ""]
    for sheet in ("experience_db", "target_fit_B", "story_bank"):
        if sheet not in wb.sheetnames:
            continue
        rows = list(wb[sheet].iter_rows(values_only=True))
        head = [str(h or "") for h in rows[0]]
        lines.append(f"## {sheet}")
        for r in rows[1:]:
            if not any(r):
                continue
            cells = [f"{h}: {str(c).strip()}" for h, c in zip(head, r) if c not in (None, "") and h]
            lines.append("- " + " / ".join(cells))
        lines.append("")
    PRIVATE.mkdir(exist_ok=True)
    (PRIVATE / "profile.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"profile.md {len(lines)} lines")


def cmd_build(cfg: dict) -> None:
    from render_site import render_page, encrypt_page
    store = load(STATE / "jobs.json", {})
    run = load(STATE / "collect_run.json", {})
    last_seen = max((v["last_seen"] for v in store.values()), default="")
    open_jobs = [v for v in store.values() if v["last_seen"] == last_seen]
    for j in open_jobs:
        a = PRIVATE / "analysis" / f"{safe(j['uid'])}.json"
        j["analysis"] = load(a, None)
    today = dt.datetime.now(KST).strftime("%Y-%m-%d")
    page = render_page(open_jobs, today, run, cfg)
    pw = env("DAILY_BOARD_PASSWORD")
    if not pw:
        raise SystemExit("DAILY_BOARD_PASSWORD 환경변수가 없어 페이지를 만들지 않았어요 (평문 공개 방지).")
    (BASE / "docs").mkdir(exist_ok=True)
    (BASE / "docs" / "index.html").write_text(encrypt_page(page, pw, today), encoding="utf-8")
    if "--preview" in sys.argv:
        (PRIVATE / "preview.html").write_text(page, encoding="utf-8")

    from render_site import REC_ORDER
    ranked = sorted([j for j in open_jobs if j.get("analysis")],
                    key=lambda j: (REC_ORDER.get(j["analysis"].get("recommend"), 9), -j["analysis"].get("fit_score", 0)))
    new_set = set(run.get("new", []))
    summary = {"date": today, "open": len(open_jobs), "new": len(new_set),
               "new_t1": sum(store[u]["tier"] == "t1" for u in new_set if u in store),
               "top": [{"company": j["company"], "title": j["title"], "fit": j["analysis"].get("fit_score"),
                        "is_new": j["uid"] in new_set} for j in ranked[:3]],
               "errors": [e.split(":")[0] for e in run.get("errors", [])][:3]}
    save(STATE / "last_run.json", summary)
    print(json.dumps(summary, ensure_ascii=False))


def cmd_publish() -> None:
    def git(*a):
        return subprocess.run(["git", "-C", str(BASE), *a], capture_output=True, text=True, encoding="utf-8")
    git("pull", "--rebase", "--autostash", "-q")
    git("add", "docs", "state/jobs.json", "state/last_run.json", "config.json", "job_bot.py", "render_site.py")
    if git("diff", "--cached", "--quiet").returncode == 0:
        print("nothing to publish")
        return
    r = git("-c", "user.name=daily-board-bot", "-c", "user.email=daily-board-bot@users.noreply.github.com",
            "commit", "-qm", f"daily build {dt.datetime.now(KST):%Y-%m-%d}")
    p = git("push", "-q")
    if p.returncode != 0:
        raise SystemExit(f"push failed: {p.stderr}")
    print("published")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["collect", "profile", "build", "publish"])
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args()
    cfg = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
    {"collect": lambda: cmd_collect(cfg), "profile": cmd_profile, "build": lambda: cmd_build(cfg),
     "publish": cmd_publish}[args.cmd]()


if __name__ == "__main__":
    main()
