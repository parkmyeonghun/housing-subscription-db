-- =====================================================================
-- 분석·추천 쿼리
-- =====================================================================

-- Q1. 사용자별 신청 가능한 특별공급의 가점과 만점 대비 비율
WITH max_points AS (
    SELECT supply_category, SUM(max_pt) AS max_total
    FROM (SELECT supply_category, criterion, MAX(points) AS max_pt
          FROM score_rule GROUP BY supply_category, criterion) t
    GROUP BY supply_category
)
SELECT u.user_name,
       s.supply_category,
       s.total_points,
       m.max_total,
       ROUND(100.0 * s.total_points / m.max_total, 1) AS score_pct
FROM v_user_score s
JOIN v_user_category c ON c.user_id = s.user_id AND c.supply_category = s.supply_category
JOIN app_user        u ON u.user_id = s.user_id
JOIN max_points      m ON m.supply_category = s.supply_category
ORDER BY u.user_id, score_pct DESC;


-- Q2. 공고별 소득 자격 판정 (가구원수 3인 이하는 3인 기준 적용)
SELECT p.product_name,
       t.supply_category,
       u.user_name,
       i.income_pct,
       q.income_limit_pct,
       CASE WHEN i.income_pct <= q.income_limit_pct THEN '충족' ELSE '초과' END AS income_check
FROM qualification q
JOIN product       p ON p.product_id = q.product_id
JOIN product_type  t ON t.type_id    = q.type_id
JOIN app_user      u ON CASE WHEN u.household_size < 3 THEN 3 ELSE u.household_size END = q.household_size
JOIN v_user_income i ON i.user_id    = u.user_id
WHERE p.status <> '분양마감'
ORDER BY p.product_id, u.user_id;


-- Q3. 맞춤 추천: 지역·소득·혼인·예산(분양가 20% 이상 자기자금) 조건을 모두 만족하는 공고를
--     사용자별 가점 순으로 정렬하고, 공고별로 지원자 간 가점 순위를 함께 제시
WITH eligible AS (
    SELECT u.user_id, u.user_name, p.product_id, p.product_name, p.region,
           t.supply_category, p.sale_price, p.apply_end, p.status
    FROM app_user u
    JOIN qualification q ON q.household_size = CASE WHEN u.household_size < 3 THEN 3 ELSE u.household_size END
    JOIN product       p ON p.product_id = q.product_id
    JOIN product_type  t ON t.type_id    = q.type_id
    JOIN v_user_income i ON i.user_id    = u.user_id
    WHERE p.status IN ('분양중', '분양예정')
      AND (q.local_resident = 'N' OR u.region = p.region)
      AND i.income_pct <= q.income_limit_pct
      AND u.budget >= p.sale_price * 0.2
      AND EXISTS (SELECT 1 FROM v_user_category c
                  WHERE c.user_id = u.user_id AND c.supply_category = t.supply_category)
)
SELECT e.user_name,
       e.product_name,
       e.supply_category,
       e.status,
       COALESCE(s.total_points, 0)                                                   AS points,
       RANK() OVER (PARTITION BY e.user_id    ORDER BY COALESCE(s.total_points, 0) DESC) AS rank_for_user,
       RANK() OVER (PARTITION BY e.product_id ORDER BY COALESCE(s.total_points, 0) DESC) AS rank_among_applicants
FROM eligible e
LEFT JOIN v_user_score s
       ON s.user_id = e.user_id AND s.supply_category = e.supply_category
ORDER BY e.user_name, rank_for_user;


-- Q4. 미래 시나리오: 계획 연도의 결혼·자녀·거주·납입 변화를 반영한 신혼부부 특별공급 예상 가점
--     (가구소득 항목은 현재 기준 유지, 청약통장은 월 1회 납입 가정)
WITH plan_metric AS (
    SELECT pl.user_id, pl.plan_year, pl.plan_marriage, pl.plan_children,
           u.residence_years + (pl.plan_year - 2024)  AS residence_years,
           u.subs_count + 12 * (pl.plan_year - 2024)  AS subs_count,
           CASE WHEN u.married = 'Y' THEN u.marriage_months + 12 * (pl.plan_year - 2024)
                ELSE 0 END                            AS marriage_months
    FROM user_plan pl
    JOIN app_user  u ON u.user_id = pl.user_id
),
plan_score AS (
    SELECT pm.user_id, pm.plan_year,
           SUM(CASE WHEN r.criterion = '미성년자녀수' AND pm.plan_children   >= r.min_value AND pm.plan_children   < r.max_value THEN r.points
                    WHEN r.criterion = '연속거주기간' AND pm.residence_years >= r.min_value AND pm.residence_years < r.max_value THEN r.points
                    WHEN r.criterion = '납입횟수'     AND pm.subs_count      >= r.min_value AND pm.subs_count      < r.max_value THEN r.points
                    WHEN r.criterion = '혼인기간'     AND pm.marriage_months >= r.min_value AND pm.marriage_months < r.max_value THEN r.points
                    ELSE 0 END) AS newlywed_points
    FROM plan_metric pm
    JOIN score_rule r ON r.supply_category = '신혼부부'
    WHERE pm.plan_marriage = 'Y'
    GROUP BY pm.user_id, pm.plan_year
)
SELECT u.user_name,
       ps.plan_year,
       ps.newlywed_points,
       COALESCE(cur.total_points, 0) AS current_points,
       ps.newlywed_points - COALESCE(cur.total_points, 0) AS gain
FROM plan_score ps
JOIN app_user u ON u.user_id = ps.user_id
LEFT JOIN v_user_score cur
       ON cur.user_id = ps.user_id AND cur.supply_category = '신혼부부' AND u.married = 'Y'
ORDER BY u.user_name, ps.plan_year;


-- Q5. 추천 공고별 자금 부족분과 이용 가능한 중도금 대출
WITH recommended AS (
    SELECT DISTINCT u.user_id, u.user_name, u.budget, p.product_name, p.sale_price
    FROM app_user u
    JOIN v_user_income i ON i.user_id = u.user_id
    JOIN qualification q ON q.household_size = CASE WHEN u.household_size < 3 THEN 3 ELSE u.household_size END
    JOIN product       p ON p.product_id = q.product_id
    JOIN product_type  t ON t.type_id    = q.type_id
    JOIN v_user_category c ON c.user_id = u.user_id AND c.supply_category = t.supply_category
    WHERE p.status IN ('분양중', '분양예정')
      AND (q.local_resident = 'N' OR u.region = p.region)
      AND i.income_pct <= q.income_limit_pct
      AND u.budget >= p.sale_price * 0.2
)
SELECT r.user_name,
       r.product_name,
       r.sale_price - r.budget                                   AS shortfall,
       ROUND(100.0 * (r.sale_price - r.budget) / r.sale_price, 1) AS shortfall_pct,
       b.bank_name,
       b.loan_name,
       b.loan_limit
FROM recommended r
JOIN bank_loan b ON b.loan_type = '중도금'
ORDER BY r.user_name, r.product_name, b.bank_name;


-- Q6. 기준일(2024-11-20)부터 7일 이내 접수 마감 공고와 소득 기준 충족 사용자 수
SELECT p.product_name,
       t.supply_category,
       p.apply_end,
       COUNT(DISTINCT CASE WHEN i.income_pct <= q.income_limit_pct THEN u.user_id END) AS income_eligible_users
FROM product p
JOIN product_type  t ON t.type_id    = p.type_id
JOIN qualification q ON q.product_id = p.product_id
LEFT JOIN app_user u ON CASE WHEN u.household_size < 3 THEN 3 ELSE u.household_size END = q.household_size
LEFT JOIN v_user_income i ON i.user_id = u.user_id
WHERE p.apply_end BETWEEN '2024-11-20' AND '2024-11-27'
GROUP BY p.product_id, p.product_name, t.supply_category, p.apply_end
ORDER BY p.apply_end;
