# daily-board

평일 16:00(KST) 로컬 Claude 예약 작업이 채용 공고를 모아 JD를 분석하고, 비밀번호로 암호화한 모바일 페이지(`docs/index.html`, GitHub Pages)를 올린다. 다음 날 08:30 GitHub Actions가 카카오톡 '나에게 보내기'로 알린다.

- `job_bot.py collect | profile | build | publish`
- 소스: 토스 채용, Greenhouse(당근), Lever(채널톡), 배민 채용, 그리팅 사용사, 사람인 오픈 API(키), 원티드 OpenAPI(키 대기)
- `render_site.py`: 페이지 렌더 + AES-GCM 암호화 (평문은 저장소에 올라가지 않음)
- `kakao_notify.py` / `kakao_auth.py`: 카톡 알림 / 최초 1회 카카오 동의
- 분석 지침·경험 데이터는 로컬 전용 (`ANALYZE.md`, `private/`)
