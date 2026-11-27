"""강원체육대회 운영지원포털의 수영 경기 일정·결과를 강원 시군별로 정리해 페이지에 반영합니다.

사용법:  python swimming/update.py [--all | --offline]

- 경기 목록(일자·부·종별·종목·시간)과 경기별 기록을 읽어, 선수마다 참가 지역(시군)을 붙입니다.
  아직 기록이 없는 경기는 참가 명단에서 찾고, 지역은 이미 확인된 선수·학교로 짐작합니다.
- 일정은 swimming/index.html의 데이터 블록에, 순위·기록은 swimming/official.json에 씁니다. 바뀔 때만 고칩니다.
- 포털에 부담을 덜려고 끝난 경기는 swimming/portal.json에 저장해 두고 다시 읽지 않습니다.
  공식 기록이 나중에 고쳐졌을 때처럼 전부 다시 읽으려면 --all, 포털에 접속하지 않고 저장된 내용으로
  페이지만 다시 만들려면 --offline 을 붙입니다.
- 포털은 짧은 시간에 요청이 몰리면 연결을 끊어서, 경기마다 1초씩 쉬고 끊기면 점점 길게 기다렸다 다시 시도합니다.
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
# 강원 시군(교육지원청) 순서와 주소 끝(#chuncheon 등)에 쓰는 이름표
REGIONS = {"춘천": "chuncheon", "원주": "wonju", "강릉": "gangneung", "동해": "donghae", "태백": "taebaek",
           "속초양양": "sokcho-yangyang", "삼척": "samcheok", "홍천": "hongcheon", "횡성": "hoengseong",
           "영월": "yeongwol", "평창": "pyeongchang", "정선": "jeongseon", "철원": "cheorwon", "화천": "hwacheon",
           "양구": "yanggu", "인제": "inje", "고성": "goseong"}
STATUS = {"DNS": "불참", "DNF": "기권", "WDR": "기권", "DQ": "실격", "DSQ": "실격", "NM": "기록 없음"}
DOW = "월화수목금토일"
CACHE_VERSION = 2  # 저장 형식이 바뀌면 올립니다. 다르면 전부 다시 읽습니다.
PAUSE = 1.0        # 경기 하나 읽을 때마다 쉬는 시간(초)

HERE = Path(__file__).parent
HTML = HERE / "index.html"
OUT = HERE / "official.json"
CACHE = HERE / "portal.json"
PROGRAM = HERE / "program.json"  # 대회 프로그램(엑셀)에서 program.py가 만든 경기 번호·레인·명단
# 프로그램과 포털의 학교 표기가 다를 때(같은 선수로 맞출 수 없는 경우) 쓰는 별칭
SCHOOL_ALIAS = {"강원체중": "강원체육중"}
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
        time.sleep(PAUSE)
    return races


def read_popup(sn):
    """경기 하나의 기록(iemList)과 참가 명단(plyrList). 계영은 팀 한 줄에 팀원 이름이 쉼표로 붙어 옵니다.
    참가 명단은 같은 종목의 1부·2부 경기가 함께 쓰는 목록이고 지역이 비어 있습니다."""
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


def refresh_cache(races, cache, everything):
    """끝나고 기록까지 올라온 경기는 그대로 두고, 나머지 경기만 포털에서 다시 읽습니다."""
    fresh, read = {}, 0
    for r in races:
        old = cache.get(r["sn"])
        if old and old.get("done") and not everything and old.get("state") == r["state"]:
            fresh[r["sn"]] = {**old, **r}
            continue
        results, roster = read_popup(r["sn"])
        read += 1
        time.sleep(PAUSE)
        # 끝난 경기라도 출전 명단만 있고 순위·기록이 비어 있으면 다음 확인 때 다시 읽습니다.
        fresh[r["sn"]] = {**r, "done": r["state"] == "종료" and any(e["rnk"] or e["rcd"] for e in results),
                          "results": results, "roster": roster if not results else []}
    return fresh, read


def parse_cat(cat):
    m = re.match(r"(남|여)자\s*(초등부|중등부|고등부)\s*(?:(\d)학년)?", cat)
    return (m.group(1), m.group(2), int(m.group(3)) if m.group(3) else 0) if m else (None, None, 0)


def round_name(group, label):
    """수영은 모두 결승이라 배지에는 부(1부·2부)를 보여 줍니다. 예선이 있으면 '2부 예선 1조'처럼."""
    m = re.match(r"(예선|준결승|결승)\s*(\d*)", label)
    if not m or m.group(1) == "결승":
        return group or label
    rnd = f"예선 {m.group(2)}조" if m.group(1) == "예선" and m.group(2) else m.group(1)
    return f"{group} {rnd}".strip()


def date_label(ymd):
    d = dt.date(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:]))
    return f"{d.month}. {d.day}.({DOW[d.weekday()]})"


def pending_label(state):
    """결과가 아직 없는 경기의 상태: 포털 상태가 '종료'면 결과 대기, '진행'이면 진행 중, 나머지는 경기 전."""
    if "종료" in state:
        return "결과 대기"
    if "진행" in state:
        return "진행 중"
    return "경기 전"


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
    """페이지의 일정 행, 결과(열쇠 → 순위·기록), 결과가 아직 없는 줄의 경기 상태(열쇠 → 경기 전·진행 중·결과 대기).
    행: [지역, 부, 학교급, 학교, 학년(학년 없는 종별은 0), 성별, 성명, 종목, 일자, 시간, 라운드, 비고, 계영 팀, 경기 번호순]
    포털에 명단·기록이 있는 경기는 포털을, 아직 없는 경기는 대회 프로그램(program.json) 명단을 씁니다."""
    # 기록에서 확인된 선수·학교의 지역, 지역의 부(1부·2부)
    player_region, school_region, region_groups = {}, {}, collections.defaultdict(collections.Counter)
    for v in cache.values():
        for e in v["results"]:
            if e["region"]:
                region_groups[e["region"]][v["group"]] += 1
                if not is_relay(v["typ"]):
                    player_region[(e["school"], e["name"])] = e["region"]
                    school_region.setdefault(e["school"], e["region"])
    group_of = {rg: c.most_common(1)[0][0] for rg, c in region_groups.items()}
    # 계영 팀원의 학교는 같은 지역·성별 개인 종목에서 찾고, 없으면 팀 이름(예: 춘천선발)을 씁니다.
    school_of = {}
    for v in cache.values():
        gender = parse_cat(v["cat"])[0]
        if is_relay(v["typ"]):
            continue
        for e in v["results"]:
            school_of.setdefault((e["region"], gender, e["name"]), e["school"])

    rows, results, pending, labels = set(), {}, {}, set()
    for v in cache.values():
        gender, level, grade = parse_cat(v["cat"])
        if not gender:
            continue
        stage = "예선" if v["label"].startswith("예선") else "결승"
        start = v["time"].split("~")[0].strip()
        entries = [(e, True) for e in v["results"]]
        # 아직 기록이 없는 경기: 지역을 아는 선수만, 그 지역이 속한 부 경기에만.
        # 대회 프로그램에 이 경기 명단이 있으면 지역·레인이 있는 프로그램 명단을 씁니다(merge_program).
        roster = [] if (v["ymd"], gender, level, grade, v["typ"], v["group"]) in program_races() else v["roster"]
        for e in roster:
            region = player_region.get((e["school"], e["name"])) or school_region.get(e["school"])
            if region and group_of.get(region, v["group"]) == v["group"]:
                entries.append(({**e, "region": region, "rnk": "", "rcd": ""}, False))
        for e, has_result in entries:
            region = e["region"] or "기타"
            names = [n for n in e["name"].split(",") if n] if is_relay(v["typ"]) else [e["name"]]
            # 계영은 팀마다 실제로 뛴 4명이 아니라 등록 명단 전체를 올리기도 합니다.
            note = (f"계영 등록 선수 {len(names)}명 중 4명 출전 — 출전 선수는 포털에 따로 나오지 않음"
                    if is_relay(v["typ"]) and len(names) > 4 else "")
            schools = set()
            for name in names:
                school = school_of.get((region, gender, name), e["school"]) if is_relay(v["typ"]) else e["school"]
                schools.add(school)
                rows.add((region, v["group"], level, school, grade, gender, name, v["typ"], date_label(v["ymd"]),
                          start, round_name(v["group"], v["label"]), note, e["school"] if is_relay(v["typ"]) else "", ""))
            labels.add(stage)
            res = value(e) if has_result else {}
            for school in schools:
                key = "|".join([region, school, gender, v["typ"], stage] if is_relay(v["typ"])
                               else [region, school, str(grade), e["name"], v["typ"], stage])
                if res:
                    results[key] = res
                else:
                    pending[key] = pending_label(v["state"])
    used_program = merge_program(cache, rows, results, pending, group_of)
    order = {name: i for i, name in enumerate(REGIONS)}
    lvl = {"초등부": 0, "중등부": 1, "고등부": 2}
    rows = sorted(rows, key=lambda r: (order.get(r[0], 99), r[0], lvl.get(r[2], 9), r[3], r[4], r[5], r[6],
                                       tuple(int(x) for x in re.findall(r"\d+", r[8])), r[9], str(r[13]).zfill(6),
                                       tuple(str(x) for x in r)))  # 마지막으로 줄 전체: 실행마다 순서가 같도록
    note = ["강원체육대회 운영지원포털 경기 일정·기록 기준"]
    if used_program:
        note.append("포털에 아직 없는 경기는 대회 프로그램(경기 번호·레인) 명단이고, 시간은 오전·오후로만 표시합니다 — "
                    "포털에 올라오면 시간·결과로 바뀝니다")
    if labels == {"결승"}:
        note.append("수영은 모든 종목을 결승 한 번으로 치르고, 지역마다 1부·2부로 나뉘어 따로 순위를 매깁니다")
    present = sorted({r[0] for r in rows}, key=lambda n: (order.get(n, 99), n))
    regions = [{"name": n, "token": REGIONS.get(n, n), "group": group_of.get(n, "")} for n in present]
    pending = {k: v for k, v in pending.items() if k not in results}
    return {"title": TITLE, "note": " / ".join(note), "regions": regions, "rows": [list(r) for r in rows]}, results, pending


def load_program():
    return json.loads(PROGRAM.read_text(encoding="utf-8")) if PROGRAM.exists() else {}


def program_races():
    """프로그램 명단을 쓸 수 있는(오늘 이후) 경기: (날짜, 성별, 학교급, 학년, 종목, 부)."""
    program = load_program()
    today = dt.datetime.now(KST).strftime("%Y%m%d")
    return {(h["ymd"], h["gender"], h["level"], h["grade"] if h["level"] == "초등부" else 0, h["event"], g)
            for h in program.get("heats", []) if h["ymd"] >= today and h["entries"] for g in h["groups"]}


def merge_program(cache, rows, results, pending, group_of):
    """포털에 아직 명단·기록이 없는 경기를 대회 프로그램 명단으로 채웁니다. 채운 줄이 있으면 True."""
    program = load_program()
    if not program:
        return False
    for region, group in program.get("groups", {}).items():
        group_of.setdefault(region, group)
    # 포털 경기: (날짜, 성별, 학교급, 학년, 종목, 부) → 경기
    portal = {}
    for v in cache.values():
        gender, level, grade = parse_cat(v["cat"])
        portal[(v["ymd"], gender, level, grade, v["typ"], v["group"])] = v
    # 학교 이름 맞추기: 같은 지역·이름의 포털 개인 기록이 있으면 그 학교, 그 짝으로 프로그램 학교 표기의 별칭도 배웁니다.
    named = {}
    for v in cache.values():
        if not is_relay(v["typ"]):
            for e in v["results"]:
                named.setdefault((e["region"], e["name"]), e["school"])
    alias = {}
    for h in program.get("heats", []):
        for p in h["entries"]:
            if (p["region"], p["name"]) in named:
                alias.setdefault((p["region"], p["school"]), named[(p["region"], p["name"])])
    # 지난 날짜에 포털 기록이 없는 경기(열리지 않았거나 기록이 없는 경기)는 '경기 전'으로 띄우지 않습니다.
    # 프로그램 명단은 오늘 이후 경기이거나, 포털에 그날 경기가 하나도 없을 때만 씁니다.
    today = dt.datetime.now(KST).strftime("%Y%m%d")
    portal_days = {v["ymd"] for v in cache.values()}
    used = False
    for h in program.get("heats", []):
        if h["ymd"] < today and h["ymd"] in portal_days:
            continue
        grade = h["grade"] if h["level"] == "초등부" else 0  # 포털 중등부는 학년이 없어 0으로 맞춥니다
        for p in h["entries"]:
            region = p["region"]
            group = group_of.get(region) if group_of.get(region) in h["groups"] else h["groups"][0]
            race = portal.get((h["ymd"], h["gender"], h["level"], grade, h["event"], group))
            if race and race["results"]:
                continue  # 포털에 출전 명단·기록이 올라온 경기는 포털을 따릅니다
            school = (named.get((region, p["name"])) or alias.get((region, p["school"]))
                      or SCHOOL_ALIAS.get(p["school"], p["school"]))
            start = race["time"].split("~")[0].strip() if race and race.get("time") else (h["session"] or h["start"])
            no = f"{h['no']}-{h['heat']}" if h["heat"] else h["no"]
            rows.add((region, group, h["level"], school, grade, h["gender"], p["name"], h["event"], date_label(h["ymd"]),
                      start, f"{no}번 {p['lane']}레인", "", "", int(h["no"]) * 10 + int(h["heat"] or 0)))
            key = "|".join([region, school, str(grade), p["name"], h["event"], "결승"])
            if key not in results:
                pending[key] = pending_label(race["state"]) if race else "경기 전"
            used = True
    return used


def main():
    everything = "--all" in sys.argv[1:]
    saved = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    cache = saved.get("races", {}) if saved.get("version") == CACHE_VERSION else {}
    if "--offline" in sys.argv[1:]:
        races, read = list(cache.values()), 0
    else:
        races = list_races()
        cache, read = refresh_cache(races, cache, everything)
    schedule, results, pending = build(cache)
    print(f"경기 {len(races)}개 (이번에 읽은 경기 {read}개) · 지역 {len(schedule['regions'])}곳 · "
          f"일정 {len(schedule['rows'])}건 · 결과 {len(results)}건 · 결과 없는 줄 {len(pending)}건")

    CACHE.write_text(json.dumps({"version": CACHE_VERSION, "races": cache}, ensure_ascii=False, indent=1,
                                sort_keys=True) + "\n", encoding="utf-8")

    html = HTML.read_text(encoding="utf-8")
    payload = json.dumps(schedule, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    new_html = BLOCK.sub(lambda m: m.group(1) + payload + m.group(3), html, count=1)
    if new_html != html:
        HTML.write_text(new_html, encoding="utf-8")
        print("index.html 일정 갱신")

    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    # r: 순위·기록, p: 결과가 아직 없는 줄의 경기 상태(경기 전·진행 중·결과 대기). 화면이 1분마다 다시 읽습니다.
    if old.get("r") != results or old.get("p", {}) != pending:
        data = {"updatedAt": dt.datetime.now(KST).isoformat(timespec="seconds"), "source": LIST_URL,
                "r": results, "p": pending}
        OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print("official.json 갱신")


if __name__ == "__main__":
    sys.exit(main())
