# 2026 교육감기 학년별 육상대회 고성 경기일정

고성 출전 학생의 경기일정을 학교·이름으로 찾고, 걸러진 일정을 PNG 이미지로 저장하는 안내 페이지입니다.
경기 결과(순위·기록·결승 진출)는 관리자가 휴대폰으로 입력하면 실시간으로 함께 표시됩니다.

- 바로 보기: https://ngryun.github.io/goseong-athletics-2026/
- 학교별 바로가기: 주소 끝에 `#gansung`(간성초) `#dohak`(도학초) `#gonghyeonjin`(공현진초) `#oho`(오호초) `#cheonjin`(천진초) `#goseong`(고성중)

## 일정 갱신

엑셀(`학생별 경기일정.xlsx`)이 바뀌면 아래 명령으로 `index.html`의 데이터를 다시 채운 뒤 커밋·푸시합니다.

```bash
python update_data.py "엑셀 파일 경로"
```

경로를 생략하면 `update_data.py`의 `DEFAULT_XLSX`를 읽습니다. 첫 번째 시트에서 `학교` 머리글 아래 행을
학교·학년·성별·성명·종목·일자·시간·라운드·비고 순서로 읽습니다. (`openpyxl` 필요)

## 경기 결과 입력

- 관리자 주소: https://ngryun.github.io/goseong-athletics-2026/?admin
  구글 계정으로 로그인한 뒤 학생 이름이나 일정 줄을 누르면 순위·기록·결승 진출·기권 등을 입력할 수 있습니다.
  카카오톡 안 브라우저에서는 구글 로그인이 막히므로 Safari나 Chrome으로 엽니다.
- 결과는 Firebase 프로젝트 `goseong-athletics-2026`의 Firestore 문서 `meet/results` 하나에 모이고, 페이지가 실시간으로 받아 보여 줍니다.
  계주는 팀 단위로, `결승(진출 시)`는 `결승`으로 묶어 저장하므로 엑셀의 라운드 표기가 바뀌어도 결과가 이어집니다.
- 입력 권한은 `firestore.rules`에 적힌 처음 관리자와, 관리자 화면의 "관리자"에서 추가한 계정에만 있습니다.
  규칙을 고치면 `firebase deploy --only firestore`로 반영합니다.

## 공식 결과 자동 반영

- `update_results.py` — [강원체육대회 운영지원포털](https://gwe.go.kr/sports/race/view.do?key=2501060067&spcpSeCd=004&raceClsCd=001)의 육상 공식 기록을
  고성 학생과 맞춰 `official.json`에 적습니다. 예선 통과 여부는 결승 명단에 이름이 있는지로 판단합니다. 표준 라이브러리만 씁니다.
  계주는 포털에 지역 선발팀(`고성선발`)으로 올라오므로, 그 팀 결과를 팀원이 있는 학교마다 똑같이 넣습니다.
  이미 받은 결과는 다시 읽지 않으며, 공식 기록이 고쳐졌을 때는 `--all`로 전부 다시 읽습니다.
- `.github/workflows/results.yml` — 대회 기간(~11/7) 한국 시간 07~21시에 5분마다 확인 → 바뀌면 커밋 → Pages가 다시 배포합니다.
  GitHub 예약 실행이 자주 늦거나 빠져서, 한 실행이 계속 돌다가 5시간 반마다 다음 실행을 스스로 띄워 이어 갑니다(매시 예약 실행은 끊겼을 때 잇는 예비용).
  Actions 탭에서 수동 실행하면 돌던 실행을 끝내고 새로 시작합니다. 페이지는 1분마다 `official.json`을 확인하고, 같은 칸은 공식 기록이 관리자 입력보다 앞섭니다.
- Actions가 커밋을 올리므로 로컬에서 고치기 전에는 먼저 `git pull` 합니다.

## 수영대회 (`swimming/`)

2026 교육감기 학년별 수영대회(11/26~28)의 강원 16개 시군 출전 학생 경기일정·결과 페이지입니다. 육상 페이지와 같은 화면(검색,
학생별·시간순 보기, 이미지 저장, 인쇄)에 지역 고르기를 더했고, 결과는 포털 공식 기록만 씁니다(휴대폰 결과 입력 기능은 없음).

- 바로 보기(전체): https://ngryun.github.io/goseong-athletics-2026/swimming/
- 지역별 바로가기: 주소 끝에 `#chuncheon`(춘천) `#wonju`(원주) `#gangneung`(강릉) `#donghae`(동해) `#taebaek`(태백)
  `#sokcho-yangyang`(속초양양) `#samcheok`(삼척) `#hongcheon`(홍천) `#hoengseong`(횡성) `#yeongwol`(영월)
  `#pyeongchang`(평창) `#cheorwon`(철원) `#hwacheon`(화천) `#yanggu`(양구) `#inje`(인제) `#goseong`(고성)
  — 학교까지는 `#goseong/대진초`처럼 붙입니다. 지역·학교 칩을 누르면 주소가 따라 바뀌므로 그대로 복사해 나누면 됩니다.
  처음 올렸던 고성 학교 주소(`#gansung` `#geojin` `#daejin` `#gwsports`)도 계속 열립니다.
- `swimming/update.py` — [포털 수영 경기 일정](https://gwe.go.kr/sports/race/view.do?key=2501060075&spcpSeCd=005&raceClsCd=002)의
  경기 시간과 기록에서 선수마다 참가 지역을 붙여, 일정은 `swimming/index.html` 데이터 블록에, 순위·기록은 `swimming/official.json`에 씁니다.
  엑셀 없이 포털만으로 만듭니다. 끝난 경기는 `swimming/portal.json`에 저장해 다시 읽지 않고,
  `--all`은 전부 다시 읽기, `--offline`은 포털에 접속하지 않고 저장된 내용으로 페이지만 다시 만들기입니다.
- 수영은 모든 종목이 결승 한 번이고 지역마다 1부·2부로 나뉘어 따로 순위를 매기므로, 일정 줄의 배지에는 부를 보여 줍니다.
- 계영은 팀에 따라 실제로 뛴 4명이 아니라 등록 명단 전체(5~14명)를 올려서, 그런 줄에는 "등록 n명 중 4명 출전" 안내를 붙입니다.
  팀원의 학교는 같은 지역·성별 개인 종목 기록에서 찾고, 없으면 팀 이름(예: 춘천선발)을 씁니다.
- 포털 서버가 중간 인증서를 빠뜨리고 보내서(2026년 11월 기준), 검증된 중간 인증서 `swimming/certs/*.pem`을
  기본 루트 인증서에 더해 씁니다. 인증서 검증은 그대로 합니다.
- 포털은 짧은 시간에 요청이 몰리면 한동안 연결을 끊습니다. 경기마다 1초씩 쉬고, 끊기면 점점 길게 기다렸다 다시 시도합니다.
- `.github/workflows/swimming.yml` — 11/28 한국 시간 07~21시에 30분마다 확인해 바뀌면 커밋합니다. Actions 탭에서 손으로도 실행할 수 있습니다.
