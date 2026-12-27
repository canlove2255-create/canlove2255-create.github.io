# Metricool 예약용 내용 만들기. 사용: python3 make_posts.py 대본.json 커밋sha 날짜(YYYY-MM-DD) 출력폴더 [번호...]
# 아침 대본(D.json): 1번=12:15, 2·3번=18·21시 예비. 오후 대본(D-pm.json): 1번=18:00, 2번=21:00. 영상 경로 cloud-news/D/ (오후는 cloud-news/D-pm/)
import sys, os, json, datetime, io, contextlib
sys.path.insert(0, "/home/user/nr"); os.chdir("/home/user/nr")
src, sha, day, out = sys.argv[1:5]
pick = [int(x) for x in sys.argv[5:]]
pm = src.endswith("-pm.json"); folder = day + ("-pm" if pm else "")
with contextlib.redirect_stdout(io.StringIO()):
    import config, config_defaults; config_defaults.fill(config)
    config.CHANNEL_NAME = "오늘의 1분 뉴스"
    import uploader
H = {"李": "이 ", "尹": "윤 ", "曺": "조 "}
def fix(s):
    for a, b in H.items(): s = s.replace(a, b)
    return s.replace("  ", " ")
st = json.load(open(src, encoding="utf-8-sig"))["stories"]
kst = datetime.timezone(datetime.timedelta(hours=9)); now = datetime.datetime.now(kst)
slots = ["18:00", "21:00"] if pm else ["12:15", "18:00", "21:00"]
for i, s in enumerate(st, 1):
    if pick and i not in pick: continue
    t = datetime.datetime.fromisoformat(f"{day}T{slots[min(i-1,len(slots)-1)]}:00+09:00")
    if t < now + datetime.timedelta(minutes=20): t = now + datetime.timedelta(minutes=20 + 30*i)
    info = {"autoPublish": True, "draft": False, "descendants": [], "firstCommentText": "", "hasNotReadNotes": False,
        "media": [f"https://raw.githubusercontent.com/canlove2255-create/canlove2255-create.github.io/{sha}/cloud-news/{folder}/{i:02d}.mp4"],
        "mediaAltText": [], "providers": [{"network": "youtube"}],
        "publicationDate": {"dateTime": t.strftime("%Y-%m-%dT%H:%M:00"), "timezone": "Asia/Seoul"}, "shortener": False,
        "text": fix(uploader.description(s))[:4900],
        "youtubeData": {"title": fix(s["title"])[:100], "type": "short", "privacy": "public", "tags": uploader.build_tags(s)[:15],
                        "category": "NEWS_POLITICS", "madeForKids": False, "isAiGeneratedContent": True}}
    json.dump({"date": t.strftime("%Y-%m-%dT%H:%M:00+09:00"), "info": info}, open(os.path.join(out, f"post{i}.json"), "w"), ensure_ascii=False)
    print(i, info["publicationDate"]["dateTime"], info["youtubeData"]["title"])
