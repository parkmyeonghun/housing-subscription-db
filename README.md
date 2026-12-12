# 맞춤형 주택청약 추천 DB

![tests](https://github.com/parkmyeonghun/housing-subscription-db/actions/workflows/tests.yml/badge.svg)

| 과목 | 기간 | 팀 · 역할 |
|---|---|---|
| 건국대학교 데이터베이스시스템 | 2024.09 – 12 | 4인 팀 — SQL 쿼리 작성, 청약·대출 데이터 수집, 발표 |

> 원 작업은 위 기간에 진행했고, 공개용으로 코드와 문서를 정리해 2026.12에 올렸습니다.

청약 정보는 공공(LH)·민간 분양처마다 흩어져 있고, 특별공급 자격과 가점 기준이 복잡해 개인이 자신에게 맞는 공고를 찾기 어렵습니다.
사용자의 가구 정보와 미래 계획을 입력받아 **신청 가능한 공고, 예상 가점, 지원자 간 순위, 필요한 대출 상품**까지 한 번에 조회하는 관계형 DB를 설계했습니다.

## 핵심 설계

| 설계 포인트 | 내용 |
|---|---|
| 배점표의 데이터화 | 다자녀·신혼부부·신생아 특별공급 배점을 `score_rule` 한 테이블에 `[이상, 미만) → 점수` 구간으로 저장. 규정이 바뀌어도 쿼리 수정 없이 행만 갱신 |
| 언피벗 + 구간 조인 | 사용자 속성을 `UNION ALL`로 항목 단위로 펼친 뒤(`v_user_metric`) 배점표와 구간 조인 한 번으로 모든 유형의 가점을 계산 |
| 소득 기준 정규화 | 가구원수별 도시근로자 월평균소득(`income_standard`) 대비 비율로 소득을 환산해, 공고마다 다른 기준(100%·120%·140%)과 바로 비교 |
| 미래 시나리오 | `user_plan`(연도별 결혼·자녀·부양 계획)으로 시점별 예상 가점을 계산해 준비 전략 제시 |
| 무결성 | PK·FK, `CHECK` 제약(분양 상태, Y/N 플래그, 가구원수 3–8), 검색용 복합 인덱스 |

## ERD

```mermaid
erDiagram
    PRODUCT_TYPE ||--o{ PRODUCT : "유형"
    PRODUCT ||--o{ QUALIFICATION : "자격 요건"
    PRODUCT_TYPE ||--o{ QUALIFICATION : "유형"
    INCOME_STANDARD ||--o{ QUALIFICATION : "가구원수"
    APP_USER ||--o{ USER_PLAN : "미래 계획"
    SCORE_RULE }o--o{ APP_USER : "구간 조인"

    PRODUCT_TYPE {
        int type_id PK
        string supply_category
        string priority_group
        string sector
    }
    PRODUCT {
        int product_id PK
        int type_id FK
        string region
        string sel_method
        bigint sale_price
        date apply_end
        string status
    }
    QUALIFICATION {
        int product_id PK
        int type_id PK
        int household_size PK
        int income_limit_pct
        char local_resident
    }
    INCOME_STANDARD {
        int household_size PK
        bigint monthly_income
    }
    APP_USER {
        int user_id PK
        int household_size
        int minor_children
        int infant_children
        int newborn_children
        int homeless_years
        int subs_count
        bigint monthly_income
        bigint budget
    }
    USER_PLAN {
        int user_id PK
        int plan_year PK
        char plan_marriage
        int plan_children
    }
    SCORE_RULE {
        string supply_category PK
        string criterion PK
        int min_value PK
        int max_value
        int points
    }
    BANK_LOAN {
        int loan_id PK
        string bank_name
        string loan_type
        string loan_limit
    }
```

## 주요 쿼리 (`sql/05_queries.sql`)

| # | 질문 | 사용 기법 |
|---|---|---|
| Q1 | 사용자별로 신청 가능한 특별공급의 가점과 만점 대비 비율은? | CTE, 구간 조인, 이중 집계(항목별 최댓값 → 유형별 합계) |
| Q2 | 공고별로 사용자의 소득이 기준을 충족하는가? (유형 자격 해당 여부도 함께 표시) | 다중 조인, `CASE` 판정, `LEFT JOIN`, 가구원수 정규화 |
| Q3 | 사용자에게 맞는 공고를 가점 순으로, 공고별 지원자 순위와 함께 추천 | `EXISTS` 상관 서브쿼리, `RANK() OVER (PARTITION BY …)` 2종 |
| Q4 | 결혼·출산 계획을 반영하면 몇 년 후 가점이 얼마나 오르는가? | 시나리오 CTE, 윈도우 함수(`MIN() OVER`)로 결혼 시점 산출, 조건부 집계 `SUM(CASE …)` |
| Q5 | 추천 공고의 자금 부족분과 참고할 중도금 대출 상품은? | CTE, 파생 지표(부족분·비율, 음수 방지) |
| Q6 | 7일 안에 마감되는 공고와 소득 기준 충족 인원은? | 기준일 파라미터 CTE, `LEFT JOIN` + `COUNT(DISTINCT CASE …)` |

### 실행 결과 예시 (Q3, 샘플 데이터)

| user | 공고 | 유형 | 가점 | 사용자 내 순위 | 공고 내 지원자 순위 |
|---|---|---|---|---|---|
| 사용자A | A지구 공공분양 1블록 | 다자녀 | 75 | 1 | 1 |
| 사용자B | A지구 공공분양 1블록 | 신혼부부 | 9 | 1 | 2 |
| 사용자C | A지구 공공분양 1블록 | 다자녀 | 60 | 1 | 2 |
| 사용자C | A지구 공공분양 1블록 | 신혼부부 | 10 | 2 | 1 |
| 사용자C | B지구 공공분양 3블록 | 신혼부부 | 10 | 2 | 1 |
| 사용자C | C지구 공공분양 2블록 | 신생아 | 8 | 4 | 1 |

## 구성

```
sql/
├── 01_schema.sql          테이블 8개, 제약 조건, 인덱스
├── 02_reference_data.sql  청약 유형, 소득 기준(2024년 적용), 특별공급 배점표, 은행 대출 상품 6종
├── 03_sample_data.sql     동작 확인용 공고·사용자 샘플
├── 04_views.sql           소득 비율, 항목 언피벗, 유형별 가점, 신청 자격 뷰
└── 05_queries.sql         분석·추천 쿼리 Q1–Q6
scripts/
├── run_demo.py            SQLite 메모리 DB에 전체 적재 후 Q1–Q6 실행
└── benchmark.py           가상 데이터 대량 생성 후 쿼리 실행 시간·인덱스 효과 측정
tests/
└── test_queries.py        배점 만점·구간 중복·가점 계산·추천 조건·시나리오·FK 제약 검증 (16개)
```

## 실행

```bash
python scripts/run_demo.py   # Q1–Q6 실행 결과 출력
pip install pytest && pytest -q   # 테스트 16개
```

GitHub Actions에서 push마다 테스트와 데모 쿼리를 자동 실행합니다.

표준 SQL로 작성했으며 SQLite 3에서 전체 실행을 확인했습니다. MySQL 8.0에서는 `sql/` 파일을 번호 순서대로 실행하면 됩니다.

## 가정과 한계

- **추천 대상은 다자녀·신혼부부·신생아 3개 유형입니다.** 생애최초·노부모부양·일반공급은 자격 판정(`v_user_category`)을 구현하지 않았습니다.
- **신생아 특별공급은 공고일 현재 2세 미만 자녀 기준입니다.** 다자녀 배점에 쓰는 영유아(만 6세 미만) 컬럼과 분리해 `newborn_children`을 따로 두었습니다.
- **Q4 시나리오 가정:** 거주기간은 해마다 +1년, 청약통장 납입은 월 1회, 소득은 현재 수준 유지, 현재 미혼이면 결혼 계획이 처음 나오는 연도에 혼인(0개월)한다고 보고 이후 해마다 12개월씩 늘립니다. 기준연도는 쿼리 맨 위 `params`에서 바꿉니다.
- **Q5의 대출 목록은 참고용입니다.** 은행별 대출 자격은 문장형 텍스트라 판정하지 못하고, 중도금 상품 전체를 붙입니다.
- **Q3·Q5가 추천 조건(지역·소득·예산·자격)을 각각 따로 작성했습니다.** 조건이 바뀌면 두 쿼리를 함께 고쳐야 하며, 뷰로 합치는 것은 개선 과제입니다.
- 배점·소득 기준은 2024년 규정 기준이라 이후 개정은 반영하지 않았습니다.

## 규모 테스트 (가상 데이터 · SQLite)

샘플 4명으로는 쿼리 성능을 알 수 없어서, 난수로 사용자와 공고를 대량 생성해 Q1–Q6의 실행 시간을 쟀습니다(`scripts/benchmark.py`, 시드 고정). 같은 데이터에서 기본 스키마 → `ANALYZE`(통계 수집) → 추가 인덱스 3개 + `ANALYZE` 순서로 측정했고, 아래는 사용자 3,000명 · 공고 600건 · 자격요건 2,398행 기준입니다(각 3회 측정의 중앙값).

| 쿼리 | 결과 행 | 기본 | ANALYZE | 인덱스 + ANALYZE |
|---|---|---|---|---|
| Q1 가점 비율 | 3,443 | 0.026초 | 0.026초 | 0.026초 |
| Q2 소득 기준 판정 | 595,927 | 1.41초 | 1.45초 | 1.46초 |
| **Q3 맞춤 추천 + 순위** | 41,883 | **37.4초** | **0.52초** | 0.45초 |
| Q4 미래 시나리오 | 1,852 | 0.027초 | 0.026초 | 0.030초 |
| Q5 자금 부족분·대출 | 125,649 | 0.82초 | 1.31초 | 4.30초 |
| Q6 마감 임박 공고 | 18 | 0.038초 | 0.038초 | 0.035초 |

- **Q3가 규모에 따라 급격히 느려졌습니다.** 사용자 1,000명에서 1.4초, 2,000명에서 11.2초, 3,000명에서 37.4초로 늘었습니다. 통계가 없는 상태에서 옵티마이저가 비효율적인 조인 순서를 골랐기 때문으로 보이며, `ANALYZE` 한 번으로 0.52초까지 줄었습니다. 추가한 인덱스의 효과는 `ANALYZE`에 비해 미미했습니다(0.52초 → 0.45초, 측정 오차 범위).
- **인덱스를 추가하자 Q5는 오히려 느려졌습니다**(0.82초 → 4.30초). 추가한 인덱스가 이 쿼리에는 도움이 되지 않았고 오히려 시간이 늘었습니다. 원인은 실행 계획(`EXPLAIN`)으로 확인하지 못했습니다. 인덱스는 쿼리마다 측정해서 넣어야 한다는 점을 확인했습니다.
- **Q2는 결과가 약 60만 행까지 늘어납니다.** 가구원수만 맞으면 모든 사용자와 모든 자격요건이 조인되는 구조라서, 실제 서비스라면 사용자 한 명 기준으로 조건을 먼저 걸어야 합니다. 개선 과제로 남겼습니다.
- 데이터가 전부 가상이고 SQLite 메모리 DB에서 측정한 값이라, MySQL이나 실제 데이터에서는 절대 시간이 다를 수 있습니다.

```bash
python scripts/benchmark.py              # 규모 3단계 (약 3~4분)
python scripts/benchmark.py 2000 400     # 사용자 수, 공고 수 직접 지정
```

## 데이터 출처

- 특별공급 배점 기준: 「주택공급에 관한 규칙」 별표, 청약홈 배점 안내
- 도시근로자 가구원수별 월평균소득: LH 청약플러스 공고 (2024년 적용 기준)
- 은행 대출 상품: 각 은행 홈페이지 (2024.12 수집)

## 기술 스택

SQL (MySQL 8.0 · SQLite 3) · ERD 설계 · Python (실행 스크립트)
