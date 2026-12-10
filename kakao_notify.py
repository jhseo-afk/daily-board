"""카카오톡 '나에게 보내기'로 오늘 공고 요약 + 페이지 링크를 보낸다 (GitHub Actions에서 실행).

env: KAKAO_REST_KEY, KAKAO_REFRESH_TOKEN (최초 등록값), KAKAO_CLIENT_SECRET(선택), SITE_URL,
     KAKAO_ROTATED_TOKEN_FILE (갱신된 refresh token을 저장할 경로. 워크플로가 암호화해서 커밋)
     KAKAO_ROTATED_TOKEN_IN (이전 실행에서 갱신·복호화된 refresh token 파일, 있으면 먼저 시도)
토큰 값은 절대 출력하지 않는다.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent


def post(url: str, data: dict, token: str | None = None) -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded;charset=utf-8")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"_error": e.code, **json.loads(e.read().decode() or "{}")}


def refresh(refresh_token: str) -> dict:
    data = {"grant_type": "refresh_token", "client_id": os.environ["KAKAO_REST_KEY"], "refresh_token": refresh_token}
    if os.environ.get("KAKAO_CLIENT_SECRET"):
        data["client_secret"] = os.environ["KAKAO_CLIENT_SECRET"]
    return post("https://kauth.kakao.com/oauth/token", data)


def main() -> None:
    summary = json.loads((BASE / "state" / "last_run.json").read_text(encoding="utf-8"))
    if not summary.get("top") and not summary.get("errors"):
        print("추천 공고 없음 → 알림 생략")
        return

    candidates = []
    rotated_in = os.environ.get("KAKAO_ROTATED_TOKEN_IN", "")
    if rotated_in and Path(rotated_in).exists():
        candidates.append(Path(rotated_in).read_text().strip())
    if os.environ.get("KAKAO_REFRESH_TOKEN"):
        candidates.append(os.environ["KAKAO_REFRESH_TOKEN"])
    tok = {}
    for rt in candidates:
        tok = refresh(rt)
        if "access_token" in tok:
            break
    if "access_token" not in tok:
        sys.exit(f"kakao token refresh failed: {tok.get('error', tok.get('_error'))} {tok.get('error_description', '')} → kakao_auth.py 다시 실행 필요")

    if tok.get("refresh_token") and os.environ.get("KAKAO_ROTATED_TOKEN_FILE"):
        Path(os.environ["KAKAO_ROTATED_TOKEN_FILE"]).write_text(tok["refresh_token"])
        print("refresh token rotated (암호화해서 저장)")

    site = os.environ["SITE_URL"]
    d = summary["date"][5:].replace("-", "/")
    lines = [f"[Daily Board] {d} 분석 · 열린 공고 {summary['open']}건 (새 공고 {summary['new']})"]
    for n, t in enumerate(summary.get("top", [])[:3], 1):
        lines.append(f"{n}. {t['company']} {t['title']} · {t['fit']}" + (" NEW" if t.get("is_new") else ""))
    if summary.get("errors"):
        lines.append("수집 오류: " + ", ".join(summary["errors"]))
    text = "\n".join(lines)[:195]

    template = {"object_type": "text", "text": text, "button_title": "공고 보기",
                "link": {"web_url": site, "mobile_web_url": site}}
    r = post("https://kapi.kakao.com/v2/api/talk/memo/default/send",
             {"template_object": json.dumps(template, ensure_ascii=False)}, tok["access_token"])
    if r.get("result_code") != 0:
        sys.exit(f"kakao send failed: {r}")
    print("kakao sent")


if __name__ == "__main__":
    main()
