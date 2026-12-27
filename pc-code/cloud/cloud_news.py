# 클라우드에서 뉴스 쇼츠 렌더 (PC 없이). 사용: python3 cloud_news.py 대본.json 출력폴더 [번호...]
import sys, os, json, glob, time
os.environ["TZ"] = "Asia/Seoul"; time.tzset()   # 화면 날짜는 한국 시간 (클라우드는 UTC)
sys.path.insert(0, "/home/user/nr"); os.chdir("/home/user/nr")
import numpy as np, sherpa_onnx as so
import config, config_defaults; config_defaults.fill(config)
config.USE_PHOTOS = False
import people
people.fetch_people = lambda story, limit=3: [dict(p, img=None, credit="") for p in (story.get("people") or [])[:limit] if p.get("name")]
import render
D = glob.glob("/home/user/nr/tts/s3/*")[0] + "/"
m = so.OfflineTtsSupertonicModelConfig(duration_predictor=D+"duration_predictor.int8.onnx", text_encoder=D+"text_encoder.int8.onnx",
    vector_estimator=D+"vector_estimator.int8.onnx", vocoder=D+"vocoder.int8.onnx", tts_json=D+"tts.json",
    unicode_indexer=D+"unicode_indexer.bin", voice_style=D+"voice.bin")
T = so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(supertonic=m, num_threads=4)))
SID = {"ko-KR-Neural2-A": 5, "ko-KR-Neural2-C": 0}
def speak(text, voice=None):
    g = so.GenerationConfig(); g.sid = SID.get(voice, 5); g.num_steps = 12; g.speed = float(getattr(config, "TTS_SPEED", 1.1)); g.extra = {"lang": "ko"}
    a = T.generate(text, g); x = np.array(a.samples, dtype=np.float32); sr = a.sample_rate
    k = np.where(abs(x) > .01)[0]
    if len(k): x = x[max(0, k[0]-200):k[-1]+800]
    n = int(len(x) * 24000 / sr)            # render 는 24kHz 기준
    return np.interp(np.linspace(0, len(x)-1, n), np.arange(len(x)), x).astype(np.float32)
src, out = sys.argv[1], sys.argv[2]; os.makedirs(out, exist_ok=True)
HANJA = {"李": "이", "尹": "윤", "曺": "조", "韓": "한", "野": "야", "與": "여", "美": "미", "中": "중", "日": "일", "北": "북",
         "檢": "검", "文": "문", "朴": "박", "金": "김", "靑": "청", "前": "전", "現": "현", "故": "고", "英": "영", "佛": "불", "獨": "독", "露": "러"}
def fix(o):                               # 글꼴에 없는 한자 약칭은 한글로
    if isinstance(o, str):
        return "".join(HANJA.get(c, c) for c in o)
    if isinstance(o, list):
        return [fix(x) for x in o]
    if isinstance(o, dict):
        return {k: fix(v) for k, v in o.items()}
    return o
stories = fix(json.load(open(src, encoding="utf-8-sig"))["stories"])
pick = [int(i) for i in sys.argv[3:]] or range(1, len(stories)+1)
for i in pick:
    s = stories[i-1]; p = os.path.join(out, f"{i:02d}.mp4")
    print("render", i, s["title"], flush=True)
    render.render(s, p, speak)
    print("done", p, os.path.getsize(p), flush=True)
