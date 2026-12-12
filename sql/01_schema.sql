-- =====================================================================
-- 맞춤형 주택청약 추천 DB · 스키마
-- 대상 DBMS: MySQL 8.0 (표준 SQL 위주로 작성, SQLite에서도 동작)
-- =====================================================================

-- 청약 유형: 공급 구분(일반/특별공급 종류) × 순위 구분 × 민간/공공
CREATE TABLE product_type (
    type_id          INTEGER      PRIMARY KEY,
    supply_category  VARCHAR(20)  NOT NULL,   -- 일반공급, 다자녀, 신혼부부, 생애최초, 노부모부양, 신생아, 무순위
    priority_group   VARCHAR(10)  NOT NULL,   -- 우선, 일반, 추첨
    sector           VARCHAR(10)  NOT NULL,   -- 공공, 민간
    CHECK (sector IN ('공공', '민간'))
);

-- 청약 공고(상품)
CREATE TABLE product (
    product_id       INTEGER      PRIMARY KEY,
    product_name     VARCHAR(100) NOT NULL,
    type_id          INTEGER      NOT NULL,
    region           VARCHAR(20)  NOT NULL,
    speculation_zone CHAR(1)      NOT NULL DEFAULT 'N',   -- 투기과열지구 Y/N
    sel_method       VARCHAR(10)  NOT NULL,                -- 가점, 추첨, 선착순
    address          VARCHAR(200),
    supply_area      DECIMAL(6,2),                         -- 공급면적(㎡)
    exclusive_area   DECIMAL(6,2),                         -- 전용면적(㎡)
    sale_price       BIGINT,                               -- 분양가(원)
    lease_deposit    BIGINT,                               -- 임대보증금(원)
    monthly_rent     BIGINT,                               -- 임대 월세(원)
    notice_date      DATE,                                 -- 입주자 모집 공고일
    apply_start      DATE,
    apply_end        DATE,
    winner_date      DATE,                                 -- 당첨자 발표일
    move_in_date     DATE,                                 -- 입주 예정일
    status           VARCHAR(10)  NOT NULL,                -- 분양예정, 분양중, 분양마감
    link             VARCHAR(300),
    FOREIGN KEY (type_id) REFERENCES product_type (type_id),
    UNIQUE (product_id, type_id),                          -- qualification이 공고의 유형과 일치하는지 검증하기 위한 키
    CHECK (speculation_zone IN ('Y', 'N')),
    CHECK (status IN ('분양예정', '분양중', '분양마감'))
);

-- 공고·유형·가구원수별 자격 요건 (소득 기준은 전년도 도시근로자 월평균소득 대비 %)
CREATE TABLE qualification (
    product_id        INTEGER  NOT NULL,
    type_id           INTEGER  NOT NULL,
    household_size    INTEGER  NOT NULL,
    income_limit_pct  INTEGER  NOT NULL,       -- 예: 100, 140
    local_resident    CHAR(1)  NOT NULL DEFAULT 'N',
    PRIMARY KEY (product_id, type_id, household_size),
    FOREIGN KEY (product_id, type_id) REFERENCES product (product_id, type_id),  -- 공고에 없는 유형의 자격요건은 저장 불가
    CHECK (household_size BETWEEN 3 AND 8)
);

-- 전년도 도시근로자 가구원수별 월평균소득 (100% 기준)
CREATE TABLE income_standard (
    household_size   INTEGER  PRIMARY KEY,     -- 3 = 3인 이하
    monthly_income   BIGINT   NOT NULL
);

-- 사용자 기본 정보
CREATE TABLE app_user (
    user_id            INTEGER      PRIMARY KEY,
    user_name          VARCHAR(30)  NOT NULL,
    age                INTEGER      NOT NULL,
    region             VARCHAR(20)  NOT NULL,
    married            CHAR(1)      NOT NULL DEFAULT 'N',
    marriage_months    INTEGER,                -- 혼인기간(개월)
    first_home         CHAR(1)      NOT NULL DEFAULT 'N',  -- 생애최초 여부
    household_size     INTEGER      NOT NULL,
    household_type     VARCHAR(10)  NOT NULL DEFAULT '해당없음',  -- 3세대이상, 한부모, 해당없음
    minor_children     INTEGER      NOT NULL DEFAULT 0,
    infant_children    INTEGER      NOT NULL DEFAULT 0,    -- 영유아(만 6세 미만): 다자녀 배점에 사용
    newborn_children   INTEGER      NOT NULL DEFAULT 0,    -- 신생아(공고일 현재 2세 미만, 태아 포함): 신생아 특별공급 자격에 사용
    homeless_years     INTEGER      NOT NULL DEFAULT 0,    -- 무주택기간
    residence_years    INTEGER      NOT NULL DEFAULT 0,    -- 해당 시·도 연속 거주기간
    subs_years         INTEGER      NOT NULL DEFAULT 0,    -- 입주자저축 가입기간
    subs_count         INTEGER      NOT NULL DEFAULT 0,    -- 청약통장 납입 횟수
    monthly_income     BIGINT       NOT NULL,              -- 가구 월평균소득
    budget             BIGINT       NOT NULL,              -- 자기자금 예산
    CHECK (married IN ('Y', 'N')),
    CHECK (first_home IN ('Y', 'N'))
);

-- 사용자 미래 계획 (시점별 가상 시나리오)
CREATE TABLE user_plan (
    user_id              INTEGER  NOT NULL,
    plan_year            INTEGER  NOT NULL,
    plan_marriage        CHAR(1)  NOT NULL DEFAULT 'N',
    plan_children        INTEGER  NOT NULL DEFAULT 0,   -- 해당 시점 예상 미성년 자녀 수
    plan_parent_support  CHAR(1)  NOT NULL DEFAULT 'N', -- 노부모 부양 예정
    PRIMARY KEY (user_id, plan_year),
    FOREIGN KEY (user_id) REFERENCES app_user (user_id)
);

-- 특별공급 배점표: 항목별 구간 [min_value, max_value) → 점수
CREATE TABLE score_rule (
    supply_category  VARCHAR(20)  NOT NULL,
    criterion        VARCHAR(30)  NOT NULL,
    min_value        INTEGER      NOT NULL,   -- 이상
    max_value        INTEGER      NOT NULL,   -- 미만
    points           INTEGER      NOT NULL,
    PRIMARY KEY (supply_category, criterion, min_value)
);

-- 은행 주택 관련 대출 상품
CREATE TABLE bank_loan (
    loan_id          INTEGER      PRIMARY KEY,
    bank_name        VARCHAR(20)  NOT NULL,
    loan_name        VARCHAR(50)  NOT NULL,
    loan_type        VARCHAR(10)  NOT NULL,   -- 중도금, 주택담보
    rate_text        VARCHAR(100),
    repayment        VARCHAR(100),
    loan_limit       VARCHAR(100),
    eligibility      VARCHAR(200)
);

CREATE INDEX idx_product_search ON product (status, region, type_id);
CREATE INDEX idx_rule_lookup    ON score_rule (supply_category, criterion, min_value, max_value);
