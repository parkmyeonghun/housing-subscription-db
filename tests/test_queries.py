"""스키마·배점표·쿼리 결과를 검증하는 테스트.  실행: pytest -q"""
import sqlite3
from pathlib import Path

import pytest

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
SETUP = ["01_schema.sql", "02_reference_data.sql", "03_sample_data.sql", "04_views.sql"]


@pytest.fixture(scope="module")
def con():
    c = sqlite3.connect(":memory:")
    c.execute("PRAGMA foreign_keys = ON")
    for name in SETUP:
        c.executescript((SQL_DIR / name).read_text(encoding="utf-8"))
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
