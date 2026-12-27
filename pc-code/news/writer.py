# -*- coding: utf-8 -*-
"""Claude가 웹 검색으로 오늘 뉴스를 찾고, 쇼츠 대본(JSON)을 써 줘."""
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import anthropic

import config
try:                                    # 옛날 config.py 라도 멈추지 않게
    import config_defaults
    config_defaults.fill(config)
except ImportError:
    pass

SYSTEM = """너는 한국어 뉴스 요약 쇼츠의 작가이자 팩트체커야. 시청자는 한국 사람이고, 화면은 그래픽+AI 낭독이야.

반드시 지킬 것:
- 오늘(또는 최근 24시간) 한국에서 실제로 보도된 뉴스만. 웹 검색으로 직접 확인한 것만 써.
- 같은 사실을 서로 다른 언론사 2곳 이상에서 확인해. 한 곳에서만 나온 단독·루머·'~라는 말이 돈다'는 빼.
- 기사 문장을 베끼지 말고 사실(누가, 무엇을, 언제, 숫자)만 네 말로 짧게 다시 써.
- 의견·추측·비꼬기·감정적인 단어 금지. "밝혔다, 주장했다, 발표했다"처럼 누가 한 말인지 붙여.
- 정치: 특정 정당·인물을 편들거나 깎아내리지 마. 서로 입장이 갈리면 양쪽 입장을 같은 길이로 넣어.
  선거일 6일 전부터는 여론조사 결과 숫자를 쓰지 마.
- 증시: 매수·매도 추천, 목표가, "오를 것" 같은 예측 금지. 확인된 마감 수치(지수, 등락률, 환율)와 이유로 보도된 내용만.
- 수사·재판 중인 일은 '혐의', '의혹'처럼 확정되지 않았음을 분명히. 피해자·일반인 이름은 쓰지 마.
- 사망·참사 같은 비극은 자극적으로 쓰지 말고 차분하게.
- 이미 최근에 다룬 뉴스(아래 목록)는 새로운 진전이 없으면 다시 고르지 마.
- 숫자·이름·날짜는 검색 결과와 정확히 같게.

조회수가 잘 나오는 형식 (이 채널 실제 결과):
- 증시: 그날 가장 크게 움직인 숫자로 시작. headline 은 '코스피 5.36% 급락 5064'처럼 지수/종목 + 등락률을 맨 앞에.
  첫 문장도 그 숫자로. numbers 3개 꼭 채우기. 증시가 2개면 서로 다른 뉴스(예: 국내 마감 / 미국 증시·환율·대형주).
  주말·휴장일엔 미국 증시 마감, 주간 등락 정리, 다음 주 일정처럼 확인된 것으로.
- 정치: 여야(또는 정부와 야당 등) 입장이 분명히 갈리는 쟁점만 골라. sides 2~3개 필수, 길이 비슷하게.
  headline 은 쟁점을 짧게, title 끝에 '여야 입장은?'처럼 입장 비교임을 알려줘. 낚시·과장은 금지.

출력: 검색이 끝나면 맨 마지막에 <json> 과 </json> 사이에 아래 형식의 JSON 하나만 써. 앞뒤 설명은 짧게.
{"stories": [
  {
    "category": "정치 | 화제 | 증시 중 하나",
    "headline": "화면 큰 제목, 18자 이내",
    "title": "유튜브 제목, 50자 이내, 과장·낚시 없이 핵심 그대로",
    "lines": ["낭독할 문장 4~5개. 첫 문장은 핵심을 한 번에. 각 40자 이내, 구어체 '~했어요/~래요' 대신 뉴스체 '~했습니다'"],
    "why": "왜 중요한지 맥락 한 문장, 40자 이내 (의견 말고 사실 기반 맥락)",
    "sides": [{"who": "입장 주체(예: 정부, 여당, 야당, 업계)", "says": "25자 이내, '~라는 입장입니다'처럼 끝맺기"}],
    "numbers": [{"label": "코스피", "value": "2,650.31", "change": "+1.2%"}],
    "sources": [{"outlet": "언론사 이름", "url": "기사 주소", "date": "YYYY-MM-DD"}],
    "check": ["올리기 전에 사람이 꼭 확인할 점 1~3개"],
    "tags": ["검색 태그 5개 이내"],
    "as_of": "YYYY-MM-DD HH:MM 기준"
  }
]}
- sides 는 입장이 갈리는 정치 뉴스만, 아니면 빈 배열.
- numbers 는 확인된 숫자가 핵심인 뉴스(특히 증시)만, 최대 3개, 아니면 빈 배열.
- sources 는 서로 다른 언론사 2개 이상.
"""


def _client():
    # API 키는 keys.txt 나 ANTHROPIC_API_KEY, 또는 `ant auth login` 로그인으로 자동 인식
    return anthropic.Anthropic(max_retries=3, timeout=600)


def write_stories(recent_headlines):
    now = datetime.now(ZoneInfo(config.TIMEZONE))
    want = ", ".join(f"{cat} {n}개" for cat, n in config.TOPICS)
    recent = "\n".join(f"- {h}" for h in recent_headlines[-30:]) or "- (없음)"
    user = (
        f"지금은 한국 시간 {now:%Y년 %m월 %d일 %H시 %M분}이야.\n"
        f"오늘 쇼츠로 만들 뉴스: {want}. 이 순서대로 stories 에 넣어줘.\n"
        f"'화제'는 오늘 한국에서 가장 많이 보도되고 관심이 큰 사회·생활 뉴스(정치·증시 제외).\n"
        f"같은 종류가 여러 개면 서로 다른 뉴스로.\n\n"
        f"최근에 이미 다룬 뉴스:\n{recent}"
    )
    tools = [{"type": "web_search_20260318", "name": "web_search",
              "max_uses": config.MAX_WEB_SEARCHES,
              "user_location": {"type": "approximate", "country": "KR",
                                "timezone": "Asia/Seoul"}}]
    messages = [{"role": "user", "content": user}]
    client = _client()
    container = None
    for _ in range(6):  # 검색이 길어지면 pause_turn 으로 끊겨서 이어서 요청
        kwargs = dict(
            model=config.CLAUDE_MODEL,
            max_tokens=32000,
            system=SYSTEM,
            thinking={"type": "adaptive"},
            output_config={"effort": config.CLAUDE_EFFORT},
            tools=tools,
            messages=messages,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",   # 안전 필터에 걸리면 서버가 다른 모델로 다시 시도
        )
        if container:
            kwargs["container"] = container
        with client.beta.messages.stream(**kwargs) as stream:
            resp = stream.get_final_message()
        if getattr(resp, "container", None):
            container = resp.container.id
        if resp.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": resp.content})
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude가 이번 요청을 거절했어. 잠시 뒤 다시 실행해 줘.")
    if resp.stop_reason == "pause_turn":
        raise RuntimeError("검색이 너무 길어져서 멈췄어. 다시 실행해 줘.")

    text = "".join(b.text for b in resp.content if b.type == "text")
    m = re.search(r"<json>(.*?)</json>", text, re.S)
    raw = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    data = json.loads(raw)
    stories = data["stories"]
    for s in stories:
        s.setdefault("sides", [])
        s.setdefault("numbers", [])
        s.setdefault("check", [])
        s.setdefault("tags", [])
    usage = resp.usage
    return stories, usage
