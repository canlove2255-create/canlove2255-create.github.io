# -*- coding: utf-8 -*-
"""구글 클라우드 TTS로 한국어 문장을 읽어서 wav(24kHz, 모노)로 저장."""
import base64
import io
import os
import wave

import numpy as np
import requests

import config
try:                                    # 옛날 config.py 라도 멈추지 않게
    import config_defaults
    config_defaults.fill(config)
except ImportError:
    pass

SR = 24000
URL = "https://texttospeech.googleapis.com/v1/text:synthesize"


def _call(text, voice):
    key = os.environ.get("GOOGLE_TTS_API_KEY", "").strip()
    if not key:
        raise RuntimeError("keys.txt 에 GOOGLE_TTS_API_KEY 가 없어요. 가이드 3단계를 봐줘.")
    body = {
        "input": {"text": text},
        "voice": {"languageCode": "ko-KR", "name": voice},
        "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": SR,
                        "speakingRate": config.TTS_SPEED},
    }
    r = requests.post(URL, params={"key": key}, json=body, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"TTS 오류 {r.status_code}: {r.text[:300]}")
    data = base64.b64decode(r.json()["audioContent"])
    with wave.open(io.BytesIO(data)) as w:
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return pcm.astype(np.float32) / 32768.0


def speak(text, voice=None):
    """문장 하나 → float32 numpy 배열 (24kHz)."""
    voice = voice or config.TTS_VOICE
    try:
        return _call(text, voice)
    except RuntimeError as e:
        backup = "ko-KR-Standard-C" if voice.endswith("C") or voice.endswith("D") else "ko-KR-Standard-A"
        if "400" in str(e) and voice != backup:
            return _call(text, backup)
        raise


def fake_speak(text, voice=None):
    """테스트용: 키 없이 길이만 맞춘 무음."""
    return np.zeros(int(SR * (0.6 + 0.11 * len(text))), dtype=np.float32)
