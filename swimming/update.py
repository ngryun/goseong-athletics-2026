"""강원체육대회 운영지원포털의 수영 경기 일정·결과에서 고성 선수를 찾아 페이지에 반영합니다.

사용법:  python swimming/update.py [--all | --offline]

- 경기 목록(일자·부·종별·종목·시간)과 경기별 명단·기록을 읽어, 참가 지역이 고성인 선수를 고릅니다.
  아직 기록이 없는 경기는 참가 명단에서 고성 학교(이미 고성으로 확인된 선수 포함)를 찾습니다.
- 일정은 swimming/index.html의 데이터 블록에, 순위·기록은 swimming/official.json에 씁니다. 바뀔 때만 고칩니다.
- 포털에 부담을 덜려고 끝난 경기는 swimming/portal.json에 저장해 두고 다시 읽지 않습니다.
  공식 기록이 나중에 고쳐졌을 때처럼 전부 다시 읽으려면 --all 을 붙입니다.
- 포털 서버가 중간 인증서를 빠뜨리고 보내서, 검증된 중간 인증서(certs/)를 기본 루트 인증서에 더해 씁니다.
  인증서 검증은 그대로 합니다. 표준 라이브러리만 씁니다.
"""
import collections
import datetime as dt
import json
import re
import ssl
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

LIST_URL = "https://gwe.go.kr/sports/race/view.do?key=2501060075&spcpSeCd=005&raceClsCd=002"
POPUP_URL = "https://gwe.go.kr/sports/race/getPopupList.do"
TITLE = "2026 교육감기 학년별 수영대회"
REGION = "고성"
# 아직 기록이 없는 경기에서 명단으로 고성 선수를 찾을 때 쓰는 고성 학교들
LOCAL_SCHOOLS = {"간성초", "거진초", "대진초", "광산초", "공현진초", "도학초", "오호초", "천진초", "현내초",
                 "고성중", "간성중", "거진중", "대진중", "간성고", "고성고"}
STATUS = {"DNS": "불참", "DNF": "기권", "WDR": "기권", "DQ": "실격", "DSQ": "실격", "NM": "기록 없음"}
DOW = "월화수목금토일"

HERE = Path(__file__).parent
HTML = HERE / "index.html"
OUT = HERE / "official.json"
CACHE = HERE / "portal.json"
CERTS = sorted((HERE / "certs").glob("*.pem"))
UA = {"User-Agent": "Mozilla/5.0 (goseong-athletics-2026 results)"}
KST = dt.timezone(dt.timedelta(hours=9))
BLOCK = re.compile(r'(<script id="schedule-data" type="application/json">)(.*?)(</script>)', re.S)

CTX = ssl.create_default_context()
for pem in CERTS:
    CTX.load_verify_locations(cafile=str(pem))


def fetch(url, data=None):
    body = urllib.parse.urlencode(data).encode() if data else None
    for attempt in range(5):  # 포털이 가끔 연결을 끊어서 3·6·12·24초 쉬며 다시 시도합니다
        try:
            req = urllib.request.Request(url, body, UA)
            with urllib.request.urlopen(req, timeout=30, context=CTX) as res:
                return res.read().decode("utf-8", "replace")
        except OSError:
            if attempt == 4:
                raise
            time.sleep(3 * 2 ** attempt)


def text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).strip()


def short_school(s):
    s = (s or "").replace(" ", "")
    return s.replace("초등학교", "초").replace("중학교", "중").replace("고등학교", "고")


def is_relay(event):
    return "계영" in event


def list_races():
    """일자별 경기 목록. 표 한 줄: 구분(부) | 종별 | 세부종목 | 경기구분 | 상태 | 경기 시간 | 경기 장소"""
    first = fetch(LIST_URL)
    days = sorted(set(re.findall(r'<option value="(20\d{6})"', first)))
    races = []
    for ymd in days:
        page = fetch(f"{LIST_URL}&raceYmd={ymd}")  # 첫 화면은 모든 날의 경기가 날짜 없이 섞여 나옵니다
        for tr in re.findall(r"<tr[^>]*>.*?</tr>", page, re.S):
            m = re.search(r"openPop\('(\d+)'\)", tr)
            if not m:
                continue
            tds = [text(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)] + [""] * 7
            races.append({"sn": m.group(1), "ymd": ymd, "group": tds[0], "cat": tds[1], "typ": tds[2],
                          "label": tds[3], "state": tds[4], "time": tds[5]})
        time.sleep(0.3)
    return races


def read_popup(sn):
    """경기 하나의 기록(iemList)과 참가 명단(plyrList). 계영은 팀 한 줄에 팀원 이름이 쉼표로 붙어 옵니다."""
    item = (json.loads(fetch(POPUP_URL, {"raceSn": sn})) or [{}])[0]
    results, roster = [], []
    for x in item.get("iemList") or []:
        results.append({"school": short_school(x.get("schlNm")), "name": (x.get("plyrNm") or "").replace(" ", ""),
                        "region": (x.get("ptcpRgnNm") or "").strip(),
                        "rnk": str(x.get("rnk") or "").strip(), "rcd": str(x.get("rcd") or "").strip()})
        if not roster:
            roster = [{"school": short_school(p.get("schlNm")), "name": (p.get("plyrNm") or "").replace(" ", "")}
                      for p in x.get("plyrList") or []]
    return results, roster


def ours(e, known):
    if e.get("region") == REGION:
        return True
    return e["school"].startswith(REGION) or e["school"] in LOCAL_SCHOOLS or (e["school"], e["name"]) in known


def refresh_cache(races, cache, everything):
    """끝나고 기록까지 올라온 경기는 그대로 두고, 나머지 경기만 포털에서 다시 읽습니다."""
    fresh = {}
    read = 0
    for r in races:
        old = cache.get(r["sn"])
        if old and old.get("done") and not everything and old.get("state") == r["state"]:
            fresh[r["sn"]] = {**old, **r}
            continue
        results, roster = read_popup(r["sn"])
        read += 1
        time.sleep(0.3)
        fresh[r["sn"]] = {**r, "done": r["state"] == "종료" and bool(results),
                          "results": [e for e in results if e["region"] == REGION or e["school"].startswith(REGION)],
                          "roster": roster if not results else []}
    # 명단에서는 고성으로 확인된 선수·고성 학교만 남깁니다.
    known = {(e["school"], e["name"]) for v in fresh.values() for e in v["results"] if not is_relay(v["typ"])}
    for v in fresh.values():
        v["roster"] = [e for e in v.get("roster", []) if ours(e, known)]
    return fresh, read


def parse_cat(cat):
    m = re.match(r"(남|여)자\s*(초등부|중등부|고등부)\s*(?:(\d)학년)?", cat)
    return (m.group(1), m.group(2), int(m.group(3)) if m.group(3) else 0) if m else (None, None, 0)


def round_name(label):
    m = re.match(r"(예선|준결승|결승)\s*(\d*)", label)
    if not m:
        return label
    if m.group(1) == "예선" and m.group(2):
        return f"예선 {m.group(2)}조"
    return m.group(1)


def date_label(ymd):
    d = dt.date(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:]))
    return f"{d.month}. {d.day}.({DOW[d.weekday()]})"


def value(e):
    v = {}
    if e["rnk"].isdigit() and int(e["rnk"]) > 0:
        v["rank"] = int(e["rnk"])
    if e["rcd"].upper() in STATUS:
        v["status"] = STATUS[e["rcd"].upper()]
    elif e["rcd"]:
        v["record"] = e["rcd"]
    return v


def build(cache):
    """페이지의 일정 행([학교, 학년, 성별, 성명, 종목, 일자, 시간, 라운드, 비고])과 결과(열쇠 → 순위·기록)."""
    # 계영 팀원의 학교는 같은 성별 개인 종목에서 찾고, 없으면 팀 이름(예: 고성선발)을 씁니다.
    school_of = {}
    for v in cache.values():
        gender = parse_cat(v["cat"])[0]
        for e in v["results"] + v["roster"]:
            if not is_relay(v["typ"]):
                school_of.setdefault((gender, e["name"]), e["school"])
    # 참가 명단은 같은 종목의 1부·2부 경기가 함께 쓰므로, 명단으로 찾은 선수는 고성이 속한 부 경기에만 넣습니다.
    home = collections.Counter(v["group"] for v in cache.values() if v["results"]).most_common(1)
    home = home[0][0] if home else None
    rows, results, groups, labels = [], {}, collections.Counter(), set()
    for v in cache.values():
        gender, level, grade = parse_cat(v["cat"])
        if not gender:
            continue
        stage = "예선" if v["label"].startswith("예선") else "결승"
        start = v["time"].split("~")[0].strip()
        roster = v["roster"] if home is None or v["group"] == home else []
        entries = [(e, True) for e in v["results"]] + [(e, False) for e in roster]
        for e, has_result in entries:
            names = [n for n in e["name"].split(",") if n] if is_relay(v["typ"]) else [e["name"]]
            schools = set()
            for name in names:
                school = school_of.get((gender, name), e["school"]) if is_relay(v["typ"]) else e["school"]
                schools.add(school)
                rows.append([school, grade, gender, name, v["typ"], date_label(v["ymd"]), start, round_name(v["label"]), ""])
            groups[v["group"]] += 1
            labels.add(stage)
            res = value(e) if has_result else {}
            if not res:
                continue
            for school in schools:
                if is_relay(v["typ"]):
                    key = "|".join([school, gender, v["typ"], stage])
                else:
                    key = "|".join([school, str(grade), e["name"], v["typ"], stage])
                results[key] = res
    order = {"초등부": 0, "중등부": 1, "고등부": 2}
    rows = sorted({tuple(r) for r in rows}, key=lambda r: (
        1 if r[0].endswith("중") or r[0].endswith("고") else 0, r[0], r[1], r[2], r[3],
        tuple(int(x) for x in re.findall(r"\d+", r[5])), r[6]))
    note = ["강원체육대회 운영지원포털 경기 일정·명단 기준"]
    if groups:
        note.append(f"고성은 {groups.most_common(1)[0][0]} 소속")
    if labels == {"결승"}:
        note.append("수영은 모든 종목을 결승 한 번으로 치릅니다")
    return {"title": TITLE, "note": " / ".join(note), "rows": [list(r) for r in rows]}, results


def main():
    everything = "--all" in sys.argv[1:]
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    if "--offline" in sys.argv[1:]:  # 포털에 접속하지 않고 저장된 portal.json으로만 다시 만듭니다
        races, read = list(cache.values()), 0
    else:
        races = list_races()
        cache, read = refresh_cache(races, cache, everything)
    schedule, results = build(cache)
    print(f"경기 {len(races)}개 (이번에 읽은 경기 {read}개) · 고성 일정 {len(schedule['rows'])}건 · 결과 {len(results)}건")

    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    html = HTML.read_text(encoding="utf-8")
    payload = json.dumps(schedule, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    new_html = BLOCK.sub(lambda m: m.group(1) + payload + m.group(3), html, count=1)
    if new_html != html:
        HTML.write_text(new_html, encoding="utf-8")
        print("index.html 일정 갱신")

    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    if old.get("r") != results:
        data = {"updatedAt": dt.datetime.now(KST).isoformat(timespec="seconds"), "source": LIST_URL, "r": results}
        OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print("official.json 갱신")


if __name__ == "__main__":
    sys.exit(main())
