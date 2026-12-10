# daily-board

평일 08:30(KST)에 채용 공고를 모아 모바일 페이지(`docs/index.html`, GitHub Pages)를 갱신하고 카카오톡 '나에게 보내기'로 알린다.

- `config.json`: 직무 키워드(T1 브랜드·캠페인 / T2 가까운 직무 / T3 서브), 제외어, 연차, 회사군, 소스
- `job_bot.py`: 수집(토스 채용 페이지 JSON, Greenhouse API, 사람인 오픈 API) → 필터 → `state/jobs.json`, `docs/index.html`
- `render_site.py`: 모바일 페이지 렌더
- `kakao_notify.py`: Actions에서 카톡 알림 / `kakao_auth.py`: 로컬에서 1회 카카오 동의 → Secrets 저장
- `.github/workflows/daily.yml`: 예약 실행. 수동 실행은 Actions 탭 → daily-board → Run workflow

Secrets: `SARAMIN_ACCESS_KEY`(선택), `KAKAO_REST_KEY`, `KAKAO_REFRESH_TOKEN`, `KAKAO_CLIENT_SECRET`(선택), `KAKAO_STATE_KEY`

로컬 실행: `python job_bot.py --dry-run` (stdlib만 사용)
