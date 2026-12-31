# PC 코드 자동 수리 규칙 (Claude 예약 작업과 다른 스레드용)

쭈야형 Windows PC의 자동 작업 5개(NewsShorts, NewsWeekly, TravelShorts, GrowthBoost, TravelWeekly)는
`selfheal.py run 작업이름`으로 실행된다. 실행 전에 이 저장소의 `pc-code/`에서 코드를 받아 덮어쓴다.

## PC가 코드를 고르는 법
- `main`과 모든 `claude/*` 브랜치의 `pc-code/manifest.json`을 보고 `version`이 가장 높은 브랜치의 파일을 받는다.
- 그래서 코드를 고칠 때는 **반드시 버전이 가장 높은 브랜치의 pc-code를 출발점으로** 삼아 내 브랜치에 복사한 뒤 고치고,
  `python pc-code/tools/make_manifest.py "무엇을 고쳤는지"`로 manifest를 다시 만들어 push한다. (다른 스레드의 수정을 덮어쓰지 않게)
- PC의 `config.py`, `keys.txt`, 토큰 파일은 절대 덮어쓰지 않는다. `pc-code/news/config.py`는 **기본값 전용**:
  PC config.py에 없는 대문자 설정만 이 값으로 채워진다. 새 설정을 추가하면 여기에도 꼭 넣는다.
- 코드는 옛 config에서도 돌아가게 `getattr(config, "이름", 기본값)`을 쓰고, 사진·차트·썸네일 같은 선택 기능은 실패해도
  건너뛰고 영상은 계속 만든다(try/except + 로그).
- 새 파이썬 패키지가 필요하면 PC가 `No module named`를 보고 pip로 자동 설치한다(이름이 다르면 selfheal.py PIP_NAMES에 추가).

## 묶음 → PC 폴더
- news, weekly, growth → 뉴스 쇼츠 폴더 (news_shorts.py 있는 곳)
- travel → 여행 업로더 폴더 (travel_auto.py 있는 곳, .venv-travel 파이썬 3.13)
- selfheal → C:\Users\이름\selfheal (selfheal 자신도 자동 업데이트됨)
- TravelWeekly(여행 주간 롱폼)는 travel 묶음의 travel_weekly.py·travel_weekly_render.py 를 씀. 여행 폴더에 travel_weekly.py 가
  생기면 selfheal 매시간 점검이 TravelWeekly 작업(토 13:40)을 자동으로 만듦. 테스트: `python travel_weekly.py --test`
  (travel_weekly_sample.json + 가짜 음성). 설정은 travel_auto 에 없어도 travel_weekly.py DEFAULTS 로 돌아감.

## PC가 올리는 기록 (브랜치 `pc-logs`, 읽기만)
- `status/작업이름.json`: 매 실행 결과(ok/warn/fail), 시도 횟수, PC가 스스로 한 수리, 설치된 코드 버전
- `status/_pc.json`: 하루 한 번 PC 켜짐 기록
- `errors/YYYY-MM-DD_HHMM_작업이름_fail|warn.md`: 오류 보고(화면 출력, 이번 실행의 로그, PC 파일 해시, config 설정 이름)

## 수리 순서 (예약 작업이 하루 두 번)
1. `gh api "repos/canlove2255-create/canlove2255-create.github.io/contents/errors?ref=pc-logs"`로 보고 목록을 보고,
   `/mnt/project-files/selfheal/processed.txt`에 없는 것만 읽는다.
2. 원인별:
   - 코드 버그(AttributeError, KeyError, TypeError, 옛 config 등) → 최고 버전 pc-code에서 고치고, `py_compile`과 가능한 테스트
     (`weekly_news.py --test`, 렌더 함수 직접 호출 등)를 컨테이너에서 돌린 뒤 manifest 갱신 + push.
     PC는 매시간 점검에서 새 버전을 보고 실패했던 작업을 그날 다시 돌린다(하루 2번까지).
   - 로그인 만료(invalid_grant, RefreshError) / 유튜브 한도 / 채널 인증 → 코드로 못 고침. 사용자에게 할 일 한 줄로 알림.
   - warn(일부만 실패) → 같은 경고가 2번 이상 반복될 때만 고친다.
3. `status/*.json`의 last_run으로 예정 시간에 안 돈 작업(PC 꺼짐 추정)을 찾는다: NewsShorts 매일 07:30, TravelShorts 매일 12:10쯤,
   GrowthBoost 매일 13:20, NewsWeekly 일 09:30, TravelWeekly 토 13:40. 작업은 PC가 켜지면 놓친 실행을 바로 하도록 설정돼 있다. 이틀 넘게 기록이 없으면 알림.
4. 처리한 보고 파일 이름을 processed.txt에 추가하고, 배운 점은 `/mnt/project-files/selfheal/lessons.md`에 한 줄씩 남긴다
   (같은 종류 오류를 미리 막는 데 씀).
5. 고친 파일은 `/mnt/project-files/`의 해당 원본 폴더(news-shorts/, news-weekly/src/, travel-auto/pkg/, growth/pkg/)에도 복사한다.

## 12/22 추가 규칙
- 뉴스 묶음의 모든 모듈은 `import config` 다음에 `config_defaults.fill(config)`를 부른다. 새 설정은 `pc-code/news/config_defaults.py`의 CONFIG_DEFAULTS에도 꼭 넣는다(옛 config.py로도 안 멈추게).
- 기다릴 것(대본 등)이 아직 없으면 스크립트가 `[RETRY_LATER]`를 출력하고 정상 종료 → selfheal이 결과를 `wait`로 두고 매시간 점검에서 21시 전까지 다시 실행(재시도 땐 NEWS_WAIT_MINUTES=10). selfheal이 없으면 news_shorts.py가 `NewsShortsRetry` 1회 작업을 1시간 뒤로 만든다.
- 같은 날 다시 실행돼도 history.csv에 오늘 scheduled/held인 headline은 다시 올리지 않는다(다른 앱도 재실행 시 중복 방지 필수).
- PC는 코드를 raw.githubusercontent.com/<sha>/... 로 받는다(토큰 없어도 API 한도 문제 없음).

## 저녁 뉴스는 오후 최신 대본으로 (12/22)
- 아침 NewsShorts 는 첫 영상(12시)만 올리고, 18시·21시 몫은 아침 대본을 예비로 넣어 뉴스 폴더 `pending_pm.json` 에 남긴다. selfheal `check()` 가 15시부터 매시간 NewsShorts 를 다시 실행해 `scripts/날짜-pm.json`(오후 대본)으로 만들고, 공개 100분 전까지 없으면 예비로 올린다.
- 어제 15~19시대에 점검이 돈 기록(state.json `pm_seen`)이 없으면 미루지 않고 아침에 다 올린다(PC 를 오후에 끄는 날 대비). 끄려면 config `EVENING_UPDATE=False`.

## 12/24 추가 (수입 우선 전환, selfheal v4)
- selfheal 상태 저장은 `load_state()`/`save_state()` 만 쓴다(바뀐 칸만 합침). 예전엔 동시에 끝난 작업이 서로의 기록을 지웠다.
- `CATCH_UP`: 정해진 시각 + 70분 뒤에도 오늘 기록이 없으면 점검이 대신 실행(스케줄러에서 끈 작업은 안 건드림). TravelWeekly 는 수요일(실용 가이드)에도 이걸로 돈다.
- `status/_pc.json` 에 작업별 켜짐·실행 중 여부와 최근 로그 25줄이 하루 두 번 올라온다.
- 여행 쇼츠 `ending`(esim/arex/pickup/food/night/stay) → travel_auto.ENDINGS, 긴 영상 `links`·`stay_link`·`kind:"guide"` → travel_weekly. 제휴·가족 운영 공개 문구는 코드에 있으니 지우지 말 것.
- 뉴스 `why_label` → render.WHY_LABELS 에 있는 값만.

## 12/26 추가 (게임 쇼츠 업로드, selfheal v7)
- GameShorts: travel 묶음의 game_upload.py 가 완성된 게임 쇼츠를 KH Game Lab 채널에 예약 업로드. 매시간 점검이 작업(매일 14:20)을 자동으로 만듦.
- 목록은 브랜치 `claude/project-thread-61c0mn` 의 `game-shorts/queue.json`. 비어 있으면 아무것도 안 하고 로그인도 안 물어봄 → Windsor 로 올리는 동안은 비워 둘 것.
- 토큰은 token_game.json(다른 채널과 안 섞임), 로그인 창은 하루 한 번만. 채널 ID 와 이미 올라간 제목을 확인해 잘못된 채널·중복 업로드를 막음.
- 올린 기록: 여행 폴더 game_history.csv → `pc-logs` 의 `status/game_history.csv`.
