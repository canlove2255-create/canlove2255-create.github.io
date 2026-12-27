# -*- coding: utf-8 -*-
"""옛날 config.py 에 없는 설정을 채우는 기본값. 네 config.py 에 있는 값은 절대 안 바꿔.
news_shorts.py · render.py 등이 시작할 때 fill(config) 를 불러. 새 설정을 추가하면 여기에도 넣기."""

CONFIG_DEFAULTS = {
    "CHANNEL_NAME": "오늘의 1분 뉴스",
    "TIMEZONE": "Asia/Seoul",
    "TTS_VOICE": "ko-KR-Neural2-C",
    "TTS_SPEED": 1.12,
    "ANCHORS": {"seoha": {"name": "서하", "voice": "ko-KR-Neural2-A"},
                "jion": {"name": "지온", "voice": "ko-KR-Neural2-C"}},
    "ANCHOR_BY_CATEGORY": {"정치": "seoha", "화제": "seoha", "증시": "jion"},
    "CATEGORY_ID": "25",
    "LANGUAGE": "ko",
    "AI_DISCLOSURE": True,
    "AUTO_REVIEW": "none",
    "PUBLISH_MODE": "slots",
    "SLOTS": ["12:00", "18:00", "21:00"],
    "EVENING_UPDATE": True,
    "SCRIPT_SOURCE": "web",
    "SCRIPT_URL": "https://raw.githubusercontent.com/canlove2255-create/canlove2255-create.github.io/main/scripts/{date}.json",
    "GITHUB_REPO": "canlove2255-create/canlove2255-create.github.io",
    "SCRIPT_BRANCH_PREFIX": "claude/",
    "DRIVE_DIR": "",
    "DRIVE_WAIT_MINUTES": 90,
    "TOPICS": [("정치", 3)],
    "CLAUDE_MODEL": "claude-opus-5-5",
    "CLAUDE_EFFORT": "high",
    "MAX_WEB_SEARCHES": 12,
    "USE_PHOTOS": True,
    "BGM_STYLE": "upbeat",
    "TAG_LIMIT": 480,
    "TAGS_COMMON": ["뉴스", "오늘뉴스", "뉴스요약", "1분뉴스", "속보", "시사", "이슈"],
    "TAGS_BY_CATEGORY": {"정치": ["정치뉴스", "국회", "대통령", "여야", "더불어민주당", "국민의힘", "헌법재판소", "대법원"],
                         "화제": ["사회뉴스", "사회", "화제"],
                         "증시": ["경제뉴스", "증시", "코스피", "코스닥", "환율"]},
}


def fill(config):
    added = []
    for k, v in CONFIG_DEFAULTS.items():
        if not hasattr(config, k):
            setattr(config, k, v)
            added.append(k)
    if added and not getattr(config, "_SELFHEAL_DEFAULTS_SHOWN", False):
        config._SELFHEAL_DEFAULTS_SHOWN = True
        print(f"   (config.py 에 없던 설정은 기본값으로 채움: {', '.join(added)})")
    return added
