"""대회 프로그램 엑셀(경기순서·조·레인별 출전 명단)을 swimming/program.json으로 옮깁니다.

사용법:  python swimming/program.py "2026 교육감기 학년별 수영대회 경기 일정.xls"

- '경기순서' 시트에서 경기 번호마다 오전·오후와 시작 시각을, '참가인원' 시트에서 시군별 1부·2부를 읽습니다.
- 'n월n일' 시트의 조(예: '301 남자초등부 3학년 자유형 100M 결승 1,2부')마다 레인·성명·시군·소속을 읽습니다.
  계영·혼계영은 프로그램에 명단이 없어서 포털 기록만 씁니다.
- update.py가 program.json을 읽어, 포털에 아직 없는 경기(예: 다음 날 경기)를 이 명단으로 채웁니다.
- .xls는 xlrd(pip install xlrd), .xlsx는 openpyxl로 읽습니다.
"""
import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).with_name("program.json")
REGION_ALIAS = {"속.양": "속초양양", "속양": "속초양양"}


def load_sheets(path):
    """시트 이름 → 행 목록(값은 문자열로)."""
    def text(v):
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v if v is not None else "").strip()

    if str(path).lower().endswith(".xls"):
        import xlrd
        wb = xlrd.open_workbook(path)
        return {sh.name: [[text(sh.cell_value(i, j)) for j in range(sh.ncols)] for i in range(sh.nrows)] for sh in wb.sheets()}
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    return {ws.title: [[text(v) for v in row] for row in ws.iter_rows(values_only=True)] for ws in wb.worksheets}


def region_name(s):
    s = s.replace(" ", "")
    s = REGION_ALIAS.get(s, s)
    return re.sub(r"(시|군)$", "", s) if s not in ("속초양양",) else s


def read_groups(rows):
    """'참가인원': 1부 소계 위는 1부, 그 아래 2부 소계까지는 2부."""
    groups, cur = {}, "1부"
    for r in rows:
        name = (r[0] if r else "").replace(" ", "")
        if not name:
            continue
        if "소계" in name:
            cur = "2부" if "1부" in name else cur
            continue
        if re.search(r"(시|군|양양)$", name):
            groups[region_name(name)] = cur
    return groups


def read_sessions(rows, year):
    """'경기순서': 경기 번호 → (날짜, 오전·오후, 시작 시각)."""
    out, ymd, session, start = {}, None, "", ""
    for r in rows:
        a = (r[0] if r else "").strip()
        m = re.search(r"\((\d+)월\s*(\d+)일\)", a)
        if m:
            ymd = f"{year}{int(m.group(1)):02d}{int(m.group(2)):02d}"
            continue
        m = re.match(r"(오전|오후)경기\s*\((\d{1,2}):(\d{2})", a)
        if m:
            session, start = m.group(1), f"{int(m.group(2)):02d}:{m.group(3)}"
            continue
        m = re.match(r"^(\d{3})", a)
        if m and ymd:
            out[m.group(1)] = (ymd, session, start)
    return out


# 예: '301 남자초등부 3학년 자유형 100M 결승 1,2부', '143남자초등부 …', '… 결승 1.2부'
HEAD = re.compile(r"^(\d{3})(?:-(\d+))?\s*(남|여)자\s*(초등부|중등부)\s*(?:(\d)학년)?\s*(.+?)\s*(\d+)\s*M\s*결승\s*([\d,.\s]+)부")


def read_heats(sheets, year, sessions, groups):
    heats = []
    for name, rows in sheets.items():
        m = re.match(r"(\d+)월\s*(\d+)일", name)
        if not m:
            continue
        ymd = f"{year}{int(m.group(1)):02d}{int(m.group(2)):02d}"
        cur = None
        for r in rows:
            a = (r[0] if r else "").strip()
            h = HEAD.match(re.sub(r"\s+", " ", a))
            if h:
                no, heat, gender, level, grade, ev, dist, grp = h.groups()
                sess = sessions.get(no, (ymd, "", ""))
                cur = {"no": no, "heat": heat or "", "ymd": ymd, "session": sess[1], "start": sess[2],
                       "gender": gender, "level": level, "grade": int(grade) if grade else 0,
                       "event": f"{ev.replace(' ', '')} {dist}m",
                       "groups": [f"{g}부" for g in re.findall(r"\d", grp)], "entries": []}
                heats.append(cur)
                continue
            if cur and re.fullmatch(r"\d+", a) and len(r) > 3 and r[1].strip():
                school = r[3].replace(" ", "")
                g = re.search(r"(\d+)$", school)
                cur["entries"].append({"lane": int(a), "name": r[1].replace(" ", ""), "region": region_name(r[2]),
                                       "school": re.sub(r"\d+$", "", school), "grade": int(g.group(1)) if g else 0})
    return heats


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    path = sys.argv[1]
    sheets = load_sheets(path)
    title = next((c for rows in sheets.values() for r in rows[:3] for c in r if "수영대회" in c), "")
    year = (re.search(r"(20\d\d)", title) or re.search(r"(20\d\d)", Path(path).name) or [None, "2026"])[1]
    groups = read_groups(sheets.get("참가인원", []))
    sessions = read_sessions(sheets.get("경기순서", []), year)
    heats = read_heats(sheets, year, sessions, groups)
    data = {"source": Path(path).name, "groups": groups, "heats": heats}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    n = sum(len(h["entries"]) for h in heats)
    print(f"조 {len(heats)}개 · 출전 {n}건 · 시군 {len(groups)}곳 → {OUT.name}")


if __name__ == "__main__":
    main()
