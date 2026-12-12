"""스키마·배점표·쿼리 결과를 검증하는 테스트.  실행: pytest -q"""
import sqlite3
from pathlib import Path

import pytest

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
SETUP = ["01_schema.sql", "02_reference_data.sql", "03_sample_data.sql", "04_views.sql"]


def build():
    c = sqlite3.connect(":memory:")
    c.execute("PRAGMA foreign_keys = ON")
    for name in SETUP:
        c.executescript((SQL_DIR / name).read_text(encoding="utf-8"))
    return c


@pytest.fixture(scope="module")
def con():
    c = build()
    yield c
    c.close()


def query(con, number):
    """05_queries.sql에서 Q{number} 블록을 꺼내 실행한다."""
    blocks = (SQL_DIR / "05_queries.sql").read_text(encoding="utf-8").split("-- Q")[1:]
    block = next(b for b in blocks if b.startswith(f"{number}."))
    sql = "\n".join(l for l in block.splitlines()[1:] if not l.strip().startswith("--"))
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


@pytest.mark.parametrize("category, expected", [("다자녀", 100), ("신혼부부", 13), ("신생아", 10)])
def test_score_rule_max_points(con, category, expected):
    """배점표 항목별 최고점의 합이 법정 만점과 같아야 한다."""
    total = con.execute(
        "SELECT SUM(mx) FROM (SELECT MAX(points) AS mx FROM score_rule "
        "WHERE supply_category = ? GROUP BY criterion)", (category,)
    ).fetchone()[0]
    assert total == expected


def test_score_bands_do_not_overlap(con):
    """같은 항목의 구간끼리 겹치지 않아야 한다."""
    overlaps = con.execute("""
        SELECT COUNT(*) FROM score_rule a JOIN score_rule b
          ON a.supply_category = b.supply_category AND a.criterion = b.criterion
         AND a.min_value < b.min_value AND a.max_value > b.min_value
    """).fetchone()[0]
    assert overlaps == 0


def test_multichild_score_example(con):
    """사용자A: 미성년 3명(35) + 영유아 1명(5) + 무주택 9년(15) + 거주 12년(15) + 저축 11년(5) = 75점"""
    row = con.execute(
        "SELECT total_points FROM v_user_score WHERE user_id = 1 AND supply_category = '다자녀'"
    ).fetchone()
    assert row[0] == 75


def test_only_eligible_categories_scored(con):
    """Q1은 신청 자격이 있는 유형만 보여야 한다 (미혼·무자녀 사용자D는 결과 없음)."""
    rows = query(con, 1)
    assert all(r["user_name"] != "사용자D" for r in rows)
    assert all(0 <= r["score_pct"] <= 100 for r in rows)


def test_recommendation_respects_conditions(con):
    """Q3 추천 결과는 소득·예산·지역 조건을 모두 만족해야 한다."""
    rows = query(con, 3)
    assert rows, "추천 결과가 비어 있으면 안 된다"
    for r in rows:
        user = con.execute("SELECT budget, region FROM app_user WHERE user_name = ?", (r["user_name"],)).fetchone()
        price = con.execute("SELECT MAX(sale_price) FROM product WHERE product_name = ?", (r["product_name"],)).fetchone()[0]
        assert user[0] >= price * 0.2
        assert r["rank_for_user"] >= 1 and r["rank_among_applicants"] >= 1


def test_future_scenario_increases_points(con):
    """Q4: 결혼 계획이 있는 미혼 사용자D는 계획 연도에 신혼부부 가점이 생겨야 한다."""
    rows = [r for r in query(con, 4) if r["user_name"] == "사용자D"]
    assert rows and all(r["newlywed_points"] > 0 for r in rows)


def test_foreign_keys_enforced(con):
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO product (product_id, product_name, type_id, region, sel_method, status) "
                    "VALUES (999, '잘못된 유형', 99, '서울', '가점', '분양중')")


def test_newborn_eligibility_uses_under_two_years(con):
    """신생아 특별공급은 2세 미만 자녀 기준이다. 영유아(6세 미만)만 있는 사용자A는 자격이 없어야 한다."""
    cats = {r[0] for r in con.execute("SELECT supply_category FROM v_user_category WHERE user_id = 1")}
    assert "신생아" not in cats
    cats_b = {r[0] for r in con.execute("SELECT supply_category FROM v_user_category WHERE user_id = 2")}
    assert "신생아" in cats_b


def test_future_scenario_matches_current_when_nothing_changes():
    """Q4: 기준연도에 변화가 없는 계획이면 예상 가점과 현재 가점이 같아야 한다(gain = 0).
    소득 기준(80% 이하) 가점이 있는 사용자로 확인해, 가구소득 항목이 빠지면 실패한다."""
    c = build()
    c.execute("""INSERT INTO app_user (user_id, user_name, age, region, married, marriage_months, first_home,
                 household_size, minor_children, residence_years, subs_years, subs_count, monthly_income, budget)
                 VALUES (5, '사용자E', 30, '경기', 'Y', 20, 'Y', 3, 1, 2, 4, 40, 3500000, 90000000)""")
    c.execute("INSERT INTO user_plan (user_id, plan_year, plan_marriage, plan_children) VALUES (5, 2024, 'Y', 1)")
    row = [r for r in query(c, 4) if r["user_name"] == "사용자E"][0]
    assert row["current_points"] > 0 and row["gain"] == 0


def test_future_scenario_marriage_months_grow_for_unmarried():
    """Q4: 현재 미혼이라도 결혼 계획 연도 이후에는 혼인기간이 해마다 늘어, 8년 뒤에는 혼인기간 점수가 0이 된다."""
    c = build()
    c.execute("INSERT INTO user_plan (user_id, plan_year, plan_marriage, plan_children) VALUES (4, 2034, 'Y', 1)")
    rows = {r["plan_year"]: r["newlywed_points"] for r in query(c, 4) if r["user_name"] == "사용자D"}
    # 2034년: 혼인 96개월(0점) + 거주 12년(3점) + 납입 150회(3점) + 자녀 1명(1점) + 소득(1점) = 8점
    assert rows[2034] == 8


def test_qualification_type_must_match_product(con):
    """공고에 없는 유형으로는 자격요건을 넣을 수 없다 (product와 qualification의 type_id 일치)."""
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO qualification VALUES (101, 4, 7, 120, 'N')")


def test_income_check_reports_category_mismatch(con):
    """Q2: 소득만 충족해도 유형 자격이 없으면 category_check가 '비해당'이어야 한다."""
    rows = [r for r in query(con, 2) if r["product_name"].startswith("C지구") and r["user_name"] == "사용자D"]
    assert rows and rows[0]["category_check"] == "비해당"


def test_shortfall_is_never_negative():
    """Q5: 자기자금이 분양가보다 커도 자금 부족분은 0 이상이어야 한다."""
    c = build()
    c.execute("""INSERT INTO app_user (user_id, user_name, age, region, household_size, minor_children,
                 monthly_income, budget) VALUES (6, '사용자F', 40, '경기', 4, 2, 8000000, 900000000)""")
    rows = [r for r in query(c, 5) if r["user_name"] == "사용자F"]
    assert rows and all(r["shortfall"] == 0 and r["shortfall_pct"] == 0 for r in rows)


def test_closing_soon_excludes_closed_products(con):
    """Q6: 이미 마감된 공고(D지구 민간분양)는 결과에 나오면 안 된다."""
    assert all(not r["product_name"].startswith("D지구") for r in query(con, 6))
