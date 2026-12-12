-- =====================================================================
-- 뷰: 사용자 속성을 배점 항목 단위로 세로로 펼친다 (UNION ALL 언피벗)
-- 배점표(score_rule)와 구간 조인 한 번으로 모든 특별공급 가점을 계산하기 위한 구조
-- =====================================================================

CREATE VIEW v_user_income AS
SELECT u.user_id,
       u.monthly_income,
       s.monthly_income                                        AS standard_income,
       ROUND(100.0 * u.monthly_income / s.monthly_income, 1)    AS income_pct
FROM app_user u
JOIN income_standard s
  ON s.household_size = CASE WHEN u.household_size < 3 THEN 3 ELSE u.household_size END;

CREATE VIEW v_user_metric AS
SELECT user_id, '미성년자녀수' AS criterion, minor_children  AS metric_value FROM app_user
UNION ALL
SELECT user_id, '영유아자녀수',             infant_children                 FROM app_user
UNION ALL
SELECT user_id, '세대구성',
       CASE household_type WHEN '3세대이상' THEN 1 WHEN '한부모' THEN 2 ELSE 0 END
FROM app_user
UNION ALL
SELECT user_id, '무주택기간',               homeless_years                  FROM app_user
UNION ALL
SELECT user_id, '시도거주기간',             residence_years                 FROM app_user
UNION ALL
SELECT user_id, '연속거주기간',             residence_years                 FROM app_user
UNION ALL
SELECT user_id, '저축가입기간',             subs_years                      FROM app_user
UNION ALL
SELECT user_id, '납입횟수',                 subs_count                      FROM app_user
UNION ALL
SELECT user_id, '혼인기간',                 marriage_months                 FROM app_user WHERE married = 'Y'
UNION ALL
SELECT user_id, '가구소득',
       CASE WHEN income_pct <= 80 THEN 1 ELSE 0 END
FROM v_user_income;

-- 사용자 × 특별공급 유형별 가점 (구간 조인)
CREATE VIEW v_user_score AS
SELECT m.user_id,
       r.supply_category,
       SUM(r.points) AS total_points
FROM v_user_metric m
JOIN score_rule r
  ON  r.criterion  = m.criterion
  AND m.metric_value >= r.min_value
  AND m.metric_value <  r.max_value
GROUP BY m.user_id, r.supply_category;

-- 특별공급 유형별 기본 신청 자격 (현재 다자녀·신혼부부·신생아 3개 유형만 판정한다)
--  · 다자녀: 공고일 현재 미성년 자녀 2명 이상
--  · 신혼부부: 혼인 7년(84개월) 이내
--  · 신생아: 공고일 현재 2세 미만 자녀(태아 포함) 1명 이상 (혼인 여부 무관)
CREATE VIEW v_user_category AS
SELECT user_id, '다자녀' AS supply_category FROM app_user WHERE minor_children >= 2
UNION ALL
SELECT user_id, '신혼부부' FROM app_user WHERE married = 'Y' AND marriage_months <= 84
UNION ALL
SELECT user_id, '신생아'   FROM app_user WHERE newborn_children >= 1;
