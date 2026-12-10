"""(사용자가 직접 1회 실행) 카카오 로그인 동의 → refresh token을 GitHub Secrets에 바로 저장.

토큰은 화면에 출력하지 않고 `gh secret set`으로만 넘긴다. 약 2개월 뒤 카톡 알림이 끊기면 다시 실행.
실행:  ~/.venvs/gemini-image/Scripts/python.exe kakao_auth.py
사전 준비 (developers.kakao.com):
  1) 내 애플리케이션 → 앱 만들기
  2) 앱 → 플랫폼 키 → REST API 키 확인, 리다이렉트 URI에 http://localhost:8765/callback 추가
  3) 카카오 로그인 → 사용 설정 ON
  4) 카카오 로그인 → 동의항목 → '카카오톡 메시지 전송(talk_message)' 사용으로 설정
  5) 플랫폼 → Web 사이트 도메인에 https://jhseo-afk.github.io 추가 (메시지 링크용)
"""
from __future__ import annotations

import getpass
import http.server
import json
import subprocess
import urllib.parse
import urllib.request
import webbrowser

REPO = "jhseo-afk/daily-board"
REDIRECT = "http://localhost:8765/callback"


def main() -> None:
    rest_key = getpass.getpass("카카오 REST API 키 (입력해도 화면에 안 보여요): ").strip()
    secret = getpass.getpass("Client Secret (안 켰으면 그냥 Enter): ").strip()
    code_box = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            code_box.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("카카오 연결 완료. 이 창은 닫아도 돼요.".encode())

        def log_message(self, *a):
            pass

    url = "https://kauth.kakao.com/oauth/authorize?" + urllib.parse.urlencode(
        {"client_id": rest_key, "redirect_uri": REDIRECT, "response_type": "code", "scope": "talk_message"})
    print("브라우저에서 카카오 로그인·동의를 해 주세요...")
    webbrowser.open(url)
    with http.server.HTTPServer(("localhost", 8765), H) as srv:
        while "code" not in code_box and "error" not in code_box:
            srv.handle_request()
    if "error" in code_box:
        raise SystemExit(f"동의 실패: {code_box}")

    data = {"grant_type": "authorization_code", "client_id": rest_key, "redirect_uri": REDIRECT, "code": code_box["code"]}
    if secret:
        data["client_secret"] = secret
    req = urllib.request.Request("https://kauth.kakao.com/oauth/token", data=urllib.parse.urlencode(data).encode(), method="POST")
    tok = json.loads(urllib.request.urlopen(req, timeout=20).read().decode())

    def set_secret(name: str, value: str) -> None:
        subprocess.run(["gh", "secret", "set", name, "--repo", REPO], input=value.encode(), check=True)

    set_secret("KAKAO_REST_KEY", rest_key)
    set_secret("KAKAO_REFRESH_TOKEN", tok["refresh_token"])
    if secret:
        set_secret("KAKAO_CLIENT_SECRET", secret)
    days = int(tok.get("refresh_token_expires_in", 0)) // 86400
    print(f"완료: GitHub Secrets에 저장했어요 (refresh token 유효 약 {days}일).")


if __name__ == "__main__":
    main()
