# 정부 지원 정책 찾기 (`tools/policy-finder`)

청년·농촌·귀농·지역별·주거·금융·건강·복지 정부 지원 정책을 분류·지역·키워드로 찾아보고, 관심(찜)과 신청완료 상태를 브라우저(localStorage)에 저장하는 무료 정적 웹도구입니다.

- 페이지: `https://kyh0126.github.io/portfolio/tools/policy-finder/`
- 데이터: `tools/policy-finder/data/policies.json` (정적 JSON으로만 읽으며, 브라우저 JS에는 API 키가 없습니다)
- 자동 갱신: `.github/workflows/update-policies.yml` (매일 오전 6시 KST, `workflow_dispatch` 수동 실행 가능)
- 수집 스크립트: `scripts/fetch_policies.py`

## 화면 기능

- 분류 탭: 전체 / 청년 / 농촌·귀농 / 지역별 / 주거·금융 / 건강·복지
- 지역 드롭다운: `policies.json`에 존재하는 지역 자동 집계 (전체 / 전국 / 대전 / 충남 / 경북 / 서울 / 경기 …)
- 키워드 검색: 제목·요약·지원대상·기관명 (지원 내용·태그 포함)
- 정렬: 마감 임박순(기본) / 최신순 / 제목순
- 상태 저장: 카드별 `관심` / `신청완료` 토글, `내 체크만 보기` 필터 (localStorage 키 `policy-finder-state-v1`)
- 상세 모달: 지원 내용·대상·신청 방법·신청 기간·소관 기관·문의·공식 링크(`https://`, 새 탭)
- 내보내기: 현재 필터 결과 JSON 복사 / JSON 파일 내려받기
- 상단 표시: 마지막 갱신 시각, 데이터 출처(공식 API 연동 대기/연동됨), 시드/실시간 배지

## 데이터 형식 (`data/policies.json`)

```json
{
  "meta": {
    "generatedAt": "2026-12-25T17:55:00+09:00",
    "seedVerifiedAt": "2026-12-25",
    "sourceMode": "seed",
    "apiSource": {
      "name": "행정안전부_대한민국 공공서비스(혜택) 정보",
      "endpoint": "https://api.odcloud.kr/api/gov24/v3/serviceList",
      "datasetUrl": "https://www.data.go.kr/data/15113968/openapi.do",
      "status": "pending",
      "lastFetchedAt": null,
      "liveCount": 0,
      "seedCount": 18
    },
    "categories": ["전체", "청년", "농촌·귀농", "지역별", "주거·금융", "건강·복지"]
  },
  "policies": [
    {
      "id": "seed-...",
      "title": "정책 이름",
      "category": "청년",
      "regions": ["전국"],
      "organization": "소관 기관",
      "summary": "한 줄 요약",
      "supportShort": "카드 강조 문구",
      "support": "지원 내용",
      "target": "지원 대상",
      "applyMethod": "신청 방법",
      "applyPeriod": "신청 기간 원문",
      "deadline": "2026-12-31",
      "deadlineText": "2026. 12. 31.까지",
      "deadlinePrecision": "exact",
      "link": "https://...",
      "linkLabel": "공식 안내 페이지 이름",
      "contact": "문의처",
      "tags": ["..."],
      "source": "seed",
      "verifiedAt": "2026-12-25"
    }
  ]
}
```

- `source`: `seed`(공식 안내로 직접 검증한 초기 데이터) 또는 `gov24-api`(자동 수집 실시간 항목)
- `deadlinePrecision`: `exact`(날짜 마감) / `expected`(예정, `D-day` 대신 "예정" 배지) / `always`(상시) / `text`(공고별 상이 — 실시간 항목)
- `meta.apiSource.status`: `pending`(공식 API 연동 대기, 시드만 표시) 또는 `connected`(연동됨, 실시간 항목 포함)

## `DATA_GO_KR_API_KEY` 등록 방법 (약 2분)

1. <https://www.data.go.kr/data/15113968/openapi.do> 에 접속해 로그인한 뒤 **활용신청**을 누릅니다. (자동승인, 무료)
2. **마이페이지 → 활용신청 현황 → 승인된 「행정안전부_대한민국 공공서비스(혜택) 정보」**에서 **일반 인증키(Decoding)** 값을 복사합니다.
3. GitHub 저장소 `kyh0126/portfolio` → **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `DATA_GO_KR_API_KEY`
   - Secret: 복사한 인증키 붙여넣기 → **Add secret**
4. **Actions → Update policy data (daily) → Run workflow** 로 한 번 수동 실행해 초록색 성공을 확인합니다.

> 키가 아직 없어도 워크플로는 실패하지 않습니다. `DATA_GO_KR_API_KEY secret is not set — skipping API fetch and keeping seed data.` 로그를 남기고 시드 데이터를 그대로 둔 채 정상 종료(exit 0)합니다. 인증키는 코드·로그·커밋·브라우저 어디에도 남기지 않습니다.

## 수동 실행 (로컬)

저장소 루트에서:

```bash
# 키 없이 실행: 안내 메시지만 출력하고 exit 0
python3 scripts/fetch_policies.py

# 키와 함께 실행: tools/policy-finder/data/policies.json 의 live 항목을 갱신
DATA_GO_KR_API_KEY="<인증키>" python3 scripts/fetch_policies.py

# 먼저 결과만 확인 (파일을 쓰지 않음)
DATA_GO_KR_API_KEY="<인증키>" python3 scripts/fetch_policies.py --dry-run
```

자세한 옵션(`--out`, `--max-live`, `--max-pages` 등)은 `scripts/README.md`를 참고하세요.
