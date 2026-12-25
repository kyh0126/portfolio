# scripts

## `fetch_policies.py`

행정안전부_대한민국 공공서비스(혜택) 정보 오픈API(`https://api.odcloud.kr/api/gov24/v3/serviceList`, data.go.kr `15113968`)에서 정책 목록을 받아 `tools/policy-finder/data/policies.json`의 실시간(`source: "gov24-api"`) 항목을 갱신합니다.

- 기존 시드(`source: "seed"`) 항목 18건은 그대로 보존하고, 실시간 항목만 새로 교체합니다.
- 청년·농촌·귀농·주거·금융·지역(대전·충남·경북 우선) 분야를 우선 수집하고, 시드에 이미 정리된 정책·이미 지난 기한·행정 변경신청 같은 중복/불필요 항목은 제외합니다.
- 최대 40건(`--max-live`)을 카테고리 균형(청년 10 / 농촌·귀농 8 / 지역별 14 / 주거·금융 5 / 건강·복지 3)에 맞춰 저장합니다.
- 키는 환경변수 `DATA_GO_KR_API_KEY`로만 읽고, 인코딩된 키(퍼센트 포함)와 디코딩된 키 모두 지원합니다(`enc_key = key if "%" in key else urllib.parse.quote(key, safe="")`). 로그·예외 메시지에 나타나는 키 값은 `[secret]`으로 마스킹합니다.
- 키가 비어 있으면 `DATA_GO_KR_API_KEY secret is not set — skipping API fetch and keeping seed data.` 를 출력하고 `exit 0`으로 정상 종료합니다.

### 사용법 (저장소 루트에서)

```bash
# 1) 키 없이: graceful skip 확인 (exit 0)
python3 scripts/fetch_policies.py

# 2) 결과 미리보기 (파일 쓰지 않음)
DATA_GO_KR_API_KEY="<인증키>" python3 scripts/fetch_policies.py --dry-run

# 3) 실제 갱신 (기본 출력 경로: tools/policy-finder/data/policies.json)
DATA_GO_KR_API_KEY="<인증키>" python3 scripts/fetch_policies.py

# 4) 다른 경로에 미리 저장해 보고 싶을 때
DATA_GO_KR_API_KEY="<인증키>" python3 scripts/fetch_policies.py --out /tmp/policies.preview.json
```

주요 옵션: `--data <경로>`(입력 JSON, 기본 `tools/policy-finder/data/policies.json`), `--out <경로>`(출력 경로, 기본은 `--data`와 같음), `--dry-run`, `--max-live 40`, `--per-page 1000`, `--max-pages 15`, `--timeout 40`, `--today YYYY-MM-DD`(테스트용 기준일).

### 출력 JSON 변경점

- `meta.generatedAt`: 마지막 갱신 시각(Asia/Seoul ISO 8601)
- `meta.sourceMode`: `seed` / `mixed` / `live`
- `meta.apiSource`: `status: "connected"`, `lastFetchedAt`, `lastTotalCount`, `lastFetchedRows`, `liveCount`, `seedCount`
- `policies`: `seed` 항목 + `gov24-api` 항목 (`serviceId`, `serviceField`, `sourceUpdatedAt`, `sourceUrl` 포함)

## `DATA_GO_KR_API_KEY` 등록 방법 (약 2분)

1. <https://www.data.go.kr/data/15113968/openapi.do> → 로그인 → **활용신청** (자동승인, 무료)
2. **마이페이지 → 활용신청 현황 → 승인된 「행정안전부_대한민국 공공서비스(혜택) 정보」** → **일반 인증키(Decoding)** 복사
3. GitHub `kyh0126/portfolio` → **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `DATA_GO_KR_API_KEY`
   - Secret: 복사한 인증키 → **Add secret**
4. **Actions → Update policy data (daily) → Run workflow** 로 1회 실행해 초록색 성공 확인

## GitHub Actions 워크플로

`.github/workflows/update-policies.yml`

- 스케줄: `cron: '0 21 * * *'` (UTC 21:00 = 매일 오전 6시 KST) + `workflow_dispatch`
- 권한: `contents: write` (데이터가 실제로 바뀐 경우에만 자동 커밋·푸시)
- Secret이 없으면 API 호출·커밋 단계를 건너뛰고 안내 로그만 남긴 채 초록색으로 끝납니다.
