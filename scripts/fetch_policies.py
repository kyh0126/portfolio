#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fetch_policies.py
-----------------
행정안전부_대한민국 공공서비스(혜택) 정보 (data.go.kr 15113968) 오픈API에서
정책(혜택) 목록을 받아 tools/policy-finder/data/policies.json 의 live 항목을 갱신합니다.

- API 키는 환경변수 DATA_GO_KR_API_KEY 로만 받습니다. 코드/로그/커밋에 키를 남기지 않습니다.
- 키가 비어 있으면 실패하지 않고 안내 메시지만 남긴 뒤 정상 종료(exit 0)합니다.
- 기존 source="seed" 항목은 그대로 보존하고, source="gov24-api" 항목만 새로 교체합니다.
- 인코딩된 키(퍼센트 포함)와 디코딩된 키를 모두 받도록 처리합니다.

사용 예 (저장소 루트에서):
    DATA_GO_KR_API_KEY="..." python3 scripts/fetch_policies.py
    DATA_GO_KR_API_KEY="..." python3 scripts/fetch_policies.py --dry-run
    DATA_GO_KR_API_KEY="..." python3 scripts/fetch_policies.py --out /tmp/policies.preview.json
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import difflib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API_URL = "https://api.odcloud.kr/api/gov24/v3/serviceList"
DATASET_URL = "https://www.data.go.kr/data/15113968/openapi.do"
API_NAME = "행정안전부_대한민국 공공서비스(혜택) 정보"
DEFAULT_DATA = "tools/policy-finder/data/policies.json"
KST = dt.timezone(dt.timedelta(hours=9))
SOURCE_LIVE = "gov24-api"
SOURCE_SEED = "seed"
SKIP_MESSAGE = "DATA_GO_KR_API_KEY secret is not set — skipping API fetch and keeping seed data."

# ----- 핵심 수집 축 (청년 · 농촌/귀농 · 주거/금융 · 지역) -----
YOUTH_TITLE_WORDS = ("청년", "청년층", "청년농", "청년창업", "청년일자리", "청년부부", "청년미래")
YOUTH_WORDS = YOUTH_TITLE_WORDS + ("만 19", "만19", "19세", "19~39", "39세 이하", "34세 이하", "청년가구")
FARM_WORDS = ("농촌", "귀농", "귀촌", "영농", "농업인", "후계농", "농어촌", "농림", "농지", "청년농")
HOUSING_WORDS = ("주거", "전세", "월세", "임차", "주택", "청약", "전월세", "보증금", "임대", "전세자금", "주택자금")
FINANCE_WORDS = ("대출", "적금", "이자", "금융", "보증료", "소득공제", "비과세", "통장", "대출이자", "이차보전")
HEALTH_WORDS = ("건강", "의료", "심리", "상담", "돌봄", "복지", "검진", "치과", "마음", "정신")
LOCAL_REGIONS = (
    "대전", "충남", "충청남도", "경북", "경상북도", "세종", "충북", "충청북도",
    "대구", "부산", "울산", "인천", "서울", "경기", "강원", "제주", "전남", "전북", "경남", "광주",
)

REGION_PATTERNS = [
    ("대전", ("대전",)),
    ("세종", ("세종",)),
    ("충남", ("충남", "충청남도")),
    ("충북", ("충북", "충청북도")),
    ("경북", ("경북", "경상북도")),
    ("경남", ("경남", "경상남도")),
    ("전남", ("전남", "전라남도")),
    ("전북", ("전북", "전라북도")),
    ("대구", ("대구",)),
    ("부산", ("부산",)),
    ("울산", ("울산",)),
    ("인천", ("인천",)),
    ("서울", ("서울",)),
    ("경기", ("경기",)),
    ("강원", ("강원",)),
    ("제주", ("제주",)),
    ("광주", ("광주",)),
]
# 수집 우선 지역 (사용자 거주·관심 지역 우선)
REGION_WEIGHT = {"대전": 12, "충남": 10, "경북": 10, "세종": 4, "충북": 3, "대구": 3, "전북": 2, "경남": 2}
# 카테고리별 live 저장 상한 (전체 40건 안에서 균형 있게)
CATEGORY_QUOTA = {"청년": 10, "농촌·귀농": 8, "지역별": 14, "주거·금융": 5, "건강·복지": 3}
SKIP_TITLE_PATTERNS = (
    "중지신청", "변경신청", "기 선정자", "기존 선정자", "연장 신청", "연장신청",
    "재신청", "포기신청", "자동신청", "해지 신청",
)
CLOSED_TEXT_PATTERNS = ("모집종료", "접수종료", "신청종료", "종료됨", "사업종료")

DATE_PATTERNS = (
    re.compile(r"(20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*일?"),
    re.compile(r"(20\d{2})(\d{2})(\d{2})"),
)
OLD_YEAR_PATTERN = re.compile(r"(20(?:1\d|2[0-5]))년")
AMOUNT_PATTERN = re.compile(r"(?:최대\s*)?\d[\d,]*(?:\.\d+)?\s*(?:만\s*원|억\s*원|천\s*만\s*원|원|%p|%)")

SECRET_VALUES: list[str] = []


def register_secret(key: str, enc_key: str) -> None:
    candidates = [key, enc_key]
    for value in candidates:
        if not value:
            continue
        for variant in (value, urllib.parse.quote(value, safe=""), urllib.parse.unquote(value)):
            if variant and variant not in SECRET_VALUES:
                SECRET_VALUES.append(variant)
    SECRET_VALUES.sort(key=len, reverse=True)


def mask(text) -> str:
    out = "" if text is None else str(text)
    for value in SECRET_VALUES:
        if value:
            out = out.replace(value, "[secret]")
    return out


def log(message: str) -> None:
    print(mask(message), flush=True)


def clean(value) -> str:
    if value is None:
        return ""
    text = str(value)
    if text.strip().lower() in ("none", "null"):
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def truncate(text: str, limit: int) -> str:
    text = clean(text)
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def parse_korean_date(value) -> dt.date | None:
    """'2026. 12. 31.', '20261231', '2026-12-31' 같은 문자열에서 마지막 날짜를 찾는다."""
    text = clean(value)
    if not text:
        return None
    found: list[dt.date] = []
    seen_spans: list[tuple[int, int]] = []
    for pattern in DATE_PATTERNS:
        for m in pattern.finditer(text):
            span = (m.start(), m.end())
            if any(s <= span[0] < e for s, e in seen_spans):
                continue
            seen_spans.append(span)
            try:
                found.append(dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
            except ValueError:
                continue
    return max(found) if found else None


def deadline_precision(period_raw: str, deadline: dt.date | None) -> str:
    text = period_raw or ""
    if deadline is not None:
        return "exact"
    if not text or any(k in text for k in ("상시", "수시", "연중", "예산 소진", "예산소진", "소진 시", "소진시")):
        return "always"
    return "text"


def looks_past_period(period, today: dt.date) -> bool:
    """'2026년 상반기', '2026. 1. ~ 2026. 1.', '26.6월 출시'처럼 이미 지난 기간을 가리키면 True."""
    text = clean(period)
    if not text:
        return False
    m = re.search(r"(20\d{2})\s*년\s*(상반기|하반기)", text)
    if m:
        year = int(m.group(1))
        end = dt.date(year, 6, 30) if m.group(2) == "상반기" else dt.date(year, 12, 31)
        if end < today:
            return True
    m = re.search(r"(20\d{2})\s*년\s*(\d)\s*분기", text)
    if m:
        year, quarter = int(m.group(1)), int(m.group(2))
        if 1 <= quarter <= 4:
            end_month = quarter * 3
            last_day = calendar.monthrange(year, end_month)[1]
            if dt.date(year, end_month, last_day) < today:
                return True
    # 일자 없이 월까지만 적힌 범위 (예: 2026. 1. ~ 2026. 1.)
    if not re.search(r"\d{1,2}\s*일", text):
        m = re.search(r"(20\d{2})\s*[.\s]\s*(\d{1,2})\s*[.월]?\s*~\s*(20\d{2})\s*[.\s]\s*(\d{1,2})", text)
        if m:
            y1, mo1, y2, mo2 = (int(x) for x in m.groups())
            if (y2, mo2) < (today.year, today.month):
                return True
    # 두 자리 연도 + 월 (예: '26.6월 출시)
    m = re.search(r"['′`]?\s*(\d{2})\s*[.\s]\s*(\d{1,2})\s*월", text)
    if m:
        year, month = 2000 + int(m.group(1)), int(m.group(2))
        if 1 <= month <= 12 and (year, month) < (today.year, today.month):
            return True
    return False


def normalize_title(value: str) -> str:
    text = clean(value).lower()
    text = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", text)
    text = re.sub(r"[^0-9a-z가-힣]", "", text)
    return text


def similar_title(a: str, b: str) -> bool:
    if not a or not b:
        return False
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if len(shorter) >= 5 and shorter in longer:
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.72


def detect_regions(title: str, agency: str) -> list[str]:
    for source in (agency, title):
        for region, needles in REGION_PATTERNS:
            if any(n in source for n in needles):
                return [region]
    return ["전국"]


def detect_category(title: str, blob: str, regions: list[str]) -> str:
    if any(w in title for w in FARM_WORDS) or (any(w in blob for w in FARM_WORDS) and "농림축산어업" in blob):
        return "농촌·귀농"
    if regions != ["전국"]:
        return "지역별"
    title_youth = any(w in title for w in YOUTH_TITLE_WORDS)
    title_housing = any(w in title for w in HOUSING_WORDS + FINANCE_WORDS)
    if title_youth and not title_housing:
        return "청년"
    if any(w in blob for w in HOUSING_WORDS) or any(w in blob for w in FINANCE_WORDS):
        return "주거·금융"
    if any(w in blob for w in HEALTH_WORDS):
        return "건강·복지"
    return "청년"


def short_support(support: str, fallback: str) -> str:
    support = clean(support)
    if not support:
        return truncate(fallback, 26)
    m = AMOUNT_PATTERN.search(support)
    if m:
        return truncate(m.group(0).replace("만 원", "만원").replace("억 원", "억원"), 26)
    first = re.split(r"[.\n。]", support)[0].strip()
    return truncate(first or support, 26)


def split_tags(*values) -> list[str]:
    tags: list[str] = []
    for value in values:
        for part in re.split(r"[|/]+", clean(value)):
            part = part.strip().replace("·", " ").strip()
            if part and part not in tags and len(part) <= 16:
                tags.append(part)
    return tags[:6]


def should_skip_row(row: dict) -> bool:
    title = clean(row.get("서비스명"))
    if not title:
        return True
    if any(p in title for p in SKIP_TITLE_PATTERNS):
        return True
    years = [int(y) for y in OLD_YEAR_PATTERN.findall(title)]
    if years and max(years) < 2026:
        return True
    period = clean(row.get("신청기한"))
    if any(p in period for p in CLOSED_TEXT_PATTERNS):
        return True
    return False


def is_candidate(row: dict) -> bool:
    title = clean(row.get("서비스명"))
    summary = clean(row.get("서비스목적요약"))
    field = clean(row.get("서비스분야"))
    agency = clean(row.get("소관기관명"))
    blob = " ".join([summary, field, agency])
    if any(w in title for w in YOUTH_TITLE_WORDS + FARM_WORDS + HOUSING_WORDS + FINANCE_WORDS):
        return True
    # 청년 대상 건강·심리·복지 제도 (제목에 '청년'이 있는 경우만)
    if any(w in title for w in YOUTH_TITLE_WORDS) and any(w in title for w in HEALTH_WORDS):
        return True
    # 지역(대전·충남·경북) 청년/주거 제도는 제목이 조금 달라도 포함
    if any(r in agency for r in ("대전", "충남", "충청남도", "경북", "경상북도")) and any(
        w in blob for w in YOUTH_WORDS + HOUSING_WORDS + FARM_WORDS + HEALTH_WORDS
    ):
        return True
    return False


def build_live_item(row: dict, today: dt.date, now_iso: str) -> dict | None:
    sid = clean(row.get("서비스ID") or row.get("서비스id") or row.get("id"))
    title = clean(row.get("서비스명") or row.get("서비스명칭"))
    if not title or should_skip_row(row):
        return None

    user_type = clean(row.get("사용자구분"))
    if user_type and not any(k in user_type for k in ("개인", "가구", "해당사항없음")):
        return None

    summary = clean(row.get("서비스목적요약") or row.get("서비스목적"))
    target = clean(row.get("지원대상"))
    support = clean(row.get("지원내용"))
    method = clean(row.get("신청방법"))
    period_raw = clean(row.get("신청기한"))
    agency = clean(row.get("소관기관명") or row.get("소관기관") or row.get("접수기관"))
    dept = clean(row.get("부서명"))
    contact_raw = clean(row.get("전화문의") or row.get("문의처"))
    field = clean(row.get("서비스분야"))
    link_raw = clean(row.get("상세조회URL"))
    updated_raw = clean(row.get("수정일시"))
    org_type = clean(row.get("소관기관유형"))

    if not (summary or target or support):
        return None

    regions = detect_regions(title, agency)
    blob = " ".join([title, summary, target, field, agency])
    has_core = any(w in blob for w in YOUTH_WORDS + FARM_WORDS + HOUSING_WORDS + FINANCE_WORDS)
    if not has_core and regions == ["전국"]:
        return None

    deadline = parse_korean_date(period_raw)
    if deadline is not None and deadline < today:
        return None  # 이미 지난 날짜만 적힌 항목은 제외
    if looks_past_period(period_raw, today):
        return None  # '2026년 상반기', '26.6월 출시'처럼 지난 기간만 적힌 항목 제외
    precision = deadline_precision(period_raw, deadline)
    deadline_text = truncate(period_raw, 70) if period_raw else "상시"

    link = link_raw
    if link.startswith("http://"):
        link = "https://" + link[len("http://"):]
    if not link.startswith("https://"):
        link = DATASET_URL

    category = detect_category(title, blob, regions)

    source_updated = ""
    if re.fullmatch(r"\d{14}", updated_raw):
        source_updated = f"{updated_raw[:4]}-{updated_raw[4:6]}-{updated_raw[6:8]}"

    contact_parts = [p for p in (contact_raw, dept, agency) if p]
    contact = " / ".join(dict.fromkeys(contact_parts))[:120] or "공고 원문 확인"

    if method:
        method_text = truncate(method, 420)
        if dept or agency:
            method_text += f"\n접수·문의: {(dept + ' / ') if dept else ''}{agency}".strip()
    else:
        method_text = f"접수·문의: {(dept + ' / ') if dept else ''}{agency}".strip()

    item_id_source = sid or f"{title}-{agency}"
    safe_id = re.sub(r"[^0-9A-Za-z가-힣_-]+", "-", item_id_source).strip("-")[:60]

    return {
        "id": f"gov24-{safe_id}",
        "title": truncate(title, 80),
        "category": category,
        "regions": regions,
        "organization": truncate(agency or dept or "공공데이터포털", 60),
        "summary": truncate(summary or support, 220),
        "supportShort": short_support(support, title),
        "support": truncate(support or summary, 700),
        "target": truncate(target or "공고 원문의 지원 대상을 확인하세요.", 600),
        "applyMethod": truncate(method_text, 500),
        "applyPeriod": truncate(period_raw or "상시", 120),
        "deadline": deadline.isoformat() if deadline else None,
        "deadlineText": deadline_text or "상시",
        "deadlinePrecision": precision,
        "link": link,
        "linkLabel": f"정부24 – {truncate(title, 40)}",
        "contact": contact,
        "tags": split_tags(field, "실시간"),
        "source": SOURCE_LIVE,
        "verifiedAt": today.isoformat(),
        "fetchedAt": now_iso,
        "serviceId": sid,
        "serviceField": field,
        "sourceUpdatedAt": source_updated,
        "sourceUrl": DATASET_URL,
        "userType": user_type,
    }


def priority_score(row: dict, item: dict) -> int:
    title = clean(row.get("서비스명"))
    blob = " ".join(clean(row.get(k)) for k in ("서비스명", "서비스목적요약", "서비스목적", "지원대상", "서비스분야"))
    score = 0
    if any(w in title for w in YOUTH_TITLE_WORDS):
        score += 8
    if any(w in title for w in FARM_WORDS):
        score += 7
    if any(w in title for w in HOUSING_WORDS):
        score += 5
    if any(w in title for w in FINANCE_WORDS):
        score += 4
    if any(w in blob for w in YOUTH_WORDS):
        score += 2
    if any(w in blob for w in FARM_WORDS):
        score += 2
    if any(w in blob for w in ("전국", "지자체", "전국민", "중앙부처")) or "중앙행정기관" in clean(row.get("소관기관유형")):
        score += 2
    region = item["regions"][0]
    score += REGION_WEIGHT.get(region, 0)
    # 기한 정보가 구체적일수록(날짜/상시/예정) 우선
    if item["deadlinePrecision"] == "exact":
        score += 2
    elif item["deadlinePrecision"] == "always":
        score += 1
    try:
        views = int(float(row.get("조회수") or 0))
    except (TypeError, ValueError):
        views = 0
    score += min(views // 4000, 4)
    if len(title) <= 2:
        score -= 3
    return score


def fetch_page(enc_key: str, page: int, per_page: int, timeout: int, max_retries: int = 3) -> dict:
    params = f"serviceKey={enc_key}&page={page}&perPage={per_page}&returnType=JSON"
    url = f"{API_URL}?{params}"
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "kyh0126-portfolio-policy-finder/1.0"},
    )
    last_error: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
                status = getattr(response, "status", 200)
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"API 응답이 JSON이 아닙니다 (HTTP {status})") from exc
            if isinstance(payload, dict) and payload.get("code") not in (None, 0, "0"):
                msg = clean(payload.get("msg") or payload.get("returnAuthMsg") or "")
                raise RuntimeError(f"API 오류 code={payload.get('code')} msg={truncate(msg, 200)}")
            return payload
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", errors="replace")[:300]
            except Exception:  # noqa: BLE001
                pass
            last_error = RuntimeError(f"HTTP {exc.code} {exc.reason} {truncate(body, 160)}".strip())
            if exc.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                time.sleep(1.5 * attempt)
                continue
            raise last_error from None
        except urllib.error.URLError as exc:
            last_error = RuntimeError(f"네트워크 오류: {truncate(str(exc.reason), 160)}")
            if attempt < max_retries:
                time.sleep(1.5 * attempt)
                continue
            raise last_error from None
        except (TimeoutError, OSError) as exc:
            last_error = RuntimeError(f"요청 실패: {truncate(str(exc), 160)}")
            if attempt < max_retries:
                time.sleep(1.5 * attempt)
                continue
            raise last_error from None
    raise last_error or RuntimeError("API 요청 실패")


def extract_rows(payload: dict) -> tuple[list[dict], int]:
    rows: list[dict] = []
    total = 0
    if isinstance(payload, dict):
        if isinstance(payload.get("data"), list):
            rows = payload["data"]
            try:
                total = int(payload.get("totalCount") or payload.get("matchCount") or len(rows))
            except (TypeError, ValueError):
                total = len(rows)
        elif isinstance(payload.get("response"), dict):
            body = payload["response"].get("body", {})
            items = body.get("items", {})
            if isinstance(items, dict):
                items = items.get("item", [])
            if isinstance(items, list):
                rows = items
            try:
                total = int(body.get("totalCount") or len(rows))
            except (TypeError, ValueError):
                total = len(rows)
    return rows, total


def fetch_all(enc_key: str, per_page: int, max_pages: int, timeout: int) -> tuple[list[dict], int]:
    all_rows: list[dict] = []
    total = 0
    for page in range(1, max_pages + 1):
        payload = fetch_page(enc_key, page, per_page, timeout)
        rows, total = extract_rows(payload)
        if not rows:
            break
        all_rows.extend(rows)
        log(f"[fetch] page {page}/{max_pages}: +{len(rows)} rows (누적 {len(all_rows)} / total {total})")
        if total and len(all_rows) >= total:
            break
        if len(rows) < per_page:
            break
        time.sleep(0.25)  # 공공 API 부담을 줄이는 짧은 간격
    return all_rows, total


def load_data(path: Path) -> dict:
    if path.exists():
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {"meta": {}, "policies": []}


def select_live(
    rows: list[dict], today: dt.date, now_iso: str, max_live: int, seed_titles: list[str] | None = None
) -> list[dict]:
    """중복 제거 → 후보 필터 → 시드 중복 제외 → 카테고리 쿼터로 균형 있게 선택."""
    seed_norms = [normalize_title(t) for t in (seed_titles or [])]
    seed_norms = [n for n in seed_norms if n]
    dedup: dict[str, tuple[int, dict, dict]] = {}
    for row in rows:
        if not is_candidate(row):
            continue
        sid = clean(row.get("서비스ID") or row.get("서비스id"))
        dkey = sid or (clean(row.get("서비스명")) + "|" + clean(row.get("소관기관명")))
        item = build_live_item(row, today, now_iso)
        if not item:
            continue
        live_norm = normalize_title(item["title"])
        if seed_norms and any(similar_title(live_norm, sn) for sn in seed_norms):
            continue  # 시드에 이미 정리된 정책은 중복 수집하지 않음
        score = priority_score(row, item)
        if dkey not in dedup or score > dedup[dkey][0]:
            dedup[dkey] = (score, row, item)
    bucket: dict[str, list[tuple[int, dict]]] = {}
    for score, _row, item in dedup.values():  # type: ignore[misc]
        bucket.setdefault(item["category"], []).append((score, item))
    for items in bucket.values():
        items.sort(key=lambda pair: (-pair[0], pair[1]["title"]))

    selected: list[tuple[int, dict]] = []
    seen_ids: set[str] = set()
    for category, quota in CATEGORY_QUOTA.items():
        count = 0
        for score, item in bucket.get(category, []):
            if item["id"] in seen_ids:
                continue
            selected.append((score, item))
            seen_ids.add(item["id"])
            count += 1
            if count >= quota or len(selected) >= max_live:
                break
        if len(selected) >= max_live:
            break

    if len(selected) < max_live:
        remaining = sorted(
            (pair for items in bucket.values() for pair in items),
            key=lambda pair: (-pair[0], pair[1]["title"]),
        )
        for score, item in remaining:
            if item["id"] in seen_ids:
                continue
            selected.append((score, item))
            seen_ids.add(item["id"])
            if len(selected) >= max_live:
                break

    return [item for _, item in selected]


def main() -> int:
    parser = argparse.ArgumentParser(description="공공서비스(혜택) API로 policy-finder 데이터를 갱신합니다.")
    parser.add_argument("--data", default=os.environ.get("POLICY_DATA_PATH", DEFAULT_DATA), help="policies.json 경로")
    parser.add_argument("--out", default=None, help="(선택) 다른 경로에 결과 JSON 저장")
    parser.add_argument("--dry-run", action="store_true", help="API 호출·분류 결과만 확인하고 파일을 쓰지 않음")
    parser.add_argument("--per-page", type=int, default=1000, help="페이지당 건수 (최대 1000)")
    parser.add_argument("--max-pages", type=int, default=15, help="최대 페이지 수")
    parser.add_argument("--max-live", type=int, default=40, help="live로 저장할 최대 건수")
    parser.add_argument("--live-quota", action="store_true", help="(진단용) live 후보 상한을 크게 열어 분포를 확인")
    parser.add_argument("--timeout", type=int, default=40, help="요청 타임아웃(초)")
    parser.add_argument("--today", default=None, help="(테스트용) 기준 날짜 YYYY-MM-DD")
    args = parser.parse_args()

    key = os.environ.get("DATA_GO_KR_API_KEY", "").strip()
    if not key:
        log(SKIP_MESSAGE)
        return 0
    enc_key = key if "%" in key else urllib.parse.quote(key, safe="")
    register_secret(key, enc_key)

    now = dt.datetime.now(KST)
    now_iso = now.isoformat(timespec="seconds")
    today = dt.date.fromisoformat(args.today) if args.today else now.date()

    repo_default = Path(DEFAULT_DATA)
    data_path = Path(args.data)
    out_path = Path(args.out) if args.out else data_path
    if not out_path.is_absolute():
        out_path = (Path.cwd() / out_path).resolve()

    # --dry-run 에서는 저장소 파일을 읽지 않아도 되도록 기본 경로를 현재 작업 폴더 기준으로 해석
    if not data_path.is_absolute():
        candidate = Path.cwd() / data_path
        data_path = candidate if candidate.exists() or repo_default.exists() else repo_default

    log(f"[start] API={API_URL} dataset={DATASET_URL} today={today.isoformat()}")

    try:
        rows, total = fetch_all(enc_key, max(1, min(args.per_page, 1000)), max(1, args.max_pages), args.timeout)
    except Exception as exc:  # noqa: BLE001
        log(f"[error] 공공서비스 API 호출 실패: {type(exc).__name__}: {mask(str(exc))}")
        return 1

    log(f"[fetch] 수신 {len(rows)}건 (totalCount {total})")

    existing = load_data(data_path)
    old_policies = existing.get("policies", []) if isinstance(existing, dict) else []
    seeds = [p for p in old_policies if isinstance(p, dict) and p.get("source") != SOURCE_LIVE]
    old_live = [p for p in old_policies if isinstance(p, dict) and p.get("source") == SOURCE_LIVE]

    seed_titles = [clean(p.get("title")) for p in seeds if isinstance(p, dict)]
    live_items = select_live(rows, today, now_iso, max(1, args.max_live), seed_titles)

    if args.dry_run:
        from collections import Counter

        log("[dry-run] 파일을 쓰지 않습니다.")
        log(f"[dry-run] seed {len(seeds)}건 유지, live {len(live_items)}건(기존 live {len(old_live)}건 교체 예정)")
        log(f"[dry-run] 분류: {dict(Counter(i['category'] for i in live_items))}")
        log(f"[dry-run] 지역: {dict(Counter(r for i in live_items for r in i['regions']))}")
        log(f"[dry-run] 기한형식: {dict(Counter(i['deadlinePrecision'] for i in live_items))}")
        for item in live_items:
            log(
                f"  - [{item['category']}][{'/'.join(item['regions'])}] {item['title']} "
                f"| {item['deadlineText']} | {item['organization']}"
            )
        return 0

    old_meta = existing.get("meta", {}) if isinstance(existing, dict) else {}
    api_source = dict(old_meta.get("apiSource") or {})
    api_source.update(
        {
            "name": API_NAME,
            "provider": "행정안전부",
            "endpoint": API_URL,
            "datasetUrl": DATASET_URL,
            "status": "connected",
            "lastFetchedAt": now_iso,
            "lastTotalCount": total,
            "lastFetchedRows": len(rows),
            "liveCount": len(live_items),
            "seedCount": len(seeds),
            "note": "GitHub Actions가 매일 오전 6시(KST) 공공서비스(혜택) API로 live 항목을 갱신합니다.",
        }
    )
    source_mode = "mixed" if (live_items and seeds) else ("live" if live_items else "seed")
    meta = dict(old_meta)
    meta.update(
        {
            "site": old_meta.get("site", "tools/policy-finder"),
            "generatedAt": now_iso,
            "seedVerifiedAt": old_meta.get("seedVerifiedAt", "2026-12-25"),
            "sourceMode": source_mode,
            "apiSource": api_source,
            "categories": old_meta.get("categories", ["전체", "청년", "농촌·귀농", "지역별", "주거·금융", "건강·복지"]),
        }
    )

    out_doc = {"meta": meta, "policies": seeds + live_items}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(out_doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    tmp_path.replace(out_path)
    log(f"[done] 저장 완료: {out_path} (seed {len(seeds)} + live {len(live_items)} = {len(out_doc['policies'])}건)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
