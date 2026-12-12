"""가상 데이터를 대량 생성해 05_queries.sql의 쿼리 실행 시간을 측정하고,
통계 수집(ANALYZE)과 추가 인덱스 유무에 따른 차이를 비교한다.

사용법:  python scripts/benchmark.py            # 기본 규모 3단계
         python scripts/benchmark.py 20000 2000  # 사용자 수, 공고 수 직접 지정

데이터는 모두 난수로 만든 가상 값이며(고정 시드), 기준 데이터(배점표·소득 기준)만 실제 자료를 쓴다.
"""
import random
import sqlite3
import statistics
import sys
import time
from datetime import date, timedelta
from pathlib import Path

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
SETUP = ["01_schema.sql", "02_reference_data.sql", "04_views.sql"]  # 03_sample_data는 쓰지 않는다

# 스키마에 없는, 쿼리 패턴을 보고 추가해 본 인덱스
EXTRA_INDEXES = [
    "CREATE INDEX idx_qual_household ON qualification (household_size, product_id, type_id)",
    "CREATE INDEX idx_product_apply_end ON product (apply_end)",
    "CREATE INDEX idx_user_household ON app_user (household_size)",
]

REGIONS = ["서울", "경기", "인천", "부산", "대구"]
TYPE_IDS = [3, 4, 5, 6, 7, 8]
random.seed(42)


def build(con: sqlite3.Connection, n_users: int, n_products: int) -> None:
    for name in SETUP:
        con.executescript((SQL_DIR / name).read_text(encoding="utf-8"))

    base = date(2024, 11, 20)
    products, quals = [], []
    for pid in range(1, n_products + 1):
        type_id = random.choice(TYPE_IDS)
        end = base + timedelta(days=random.randint(-60, 60))
        status = random.choices(["분양예정", "분양중", "분양마감"], [2, 3, 5])[0]
        products.append((pid, f"가상지구 {pid}", type_id, random.choice(REGIONS),
                         random.choice("YN"), "가점", random.randint(300, 900) * 1_000_000,
                         (end - timedelta(days=30)).isoformat(),
                         (end - timedelta(days=4)).isoformat(), end.isoformat(), status))
        limit = random.choice([100, 120, 130, 140])
        for hs in random.sample(range(3, 9), random.randint(3, 5)):
            quals.append((pid, type_id, hs, limit, random.choice("YN")))
    con.executemany(
        "INSERT INTO product (product_id, product_name, type_id, region, speculation_zone, sel_method,"
        " sale_price, notice_date, apply_start, apply_end, status) VALUES (?,?,?,?,?,?,?,?,?,?,?)", products)
    con.executemany("INSERT INTO qualification VALUES (?,?,?,?,?)", quals)

    users, plans = [], []
    for uid in range(1, n_users + 1):
        married = random.random() < 0.6
        hs = random.randint(1, 7)
        infant = random.randint(0, 2)
        newborn = 1 if infant >= 1 and uid % 3 == 0 else 0   # 영유아 중 일부만 2세 미만(난수 흐름은 그대로 유지)
        users.append((uid, f"가상사용자{uid}", random.randint(25, 50), random.choice(REGIONS),
                      "Y" if married else "N", random.randint(1, 150) if married else None,
                      random.choice("YN"), hs, "해당없음", random.randint(0, 4), infant, newborn,
                      random.randint(0, 15), random.randint(0, 20), random.randint(0, 15),
                      random.randint(0, 180), random.randint(250, 1100) * 10_000,
                      random.randint(30, 400) * 1_000_000))
        if random.random() < 0.3:
            plans.append((uid, 2026, "Y", random.randint(0, 2), "N"))
            plans.append((uid, 2028, "Y", random.randint(0, 3), "N"))
    con.executemany("INSERT INTO app_user VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", users)
    con.executemany("INSERT INTO user_plan VALUES (?,?,?,?,?)", plans)
    con.commit()


def queries() -> list[tuple[str, str]]:
    out = []
    for block in (SQL_DIR / "05_queries.sql").read_text(encoding="utf-8").split("-- Q")[1:]:
        lines = block.splitlines()
        sql = "\n".join(l for l in lines[1:] if not l.strip().startswith("--"))
        out.append(("Q" + lines[0].split(".")[0], sql))
    return out


def time_query(con: sqlite3.Connection, sql: str, repeat: int = 3) -> tuple[float, int]:
    times, rows = [], 0
    for _ in range(repeat):
        t = time.perf_counter()
        rows = len(con.execute(sql).fetchall())
        times.append(time.perf_counter() - t)
    return statistics.median(times), rows


def run(n_users: int, n_products: int) -> None:
    """같은 데이터에서 세 단계를 순서대로 측정한다: 기본 스키마 → ANALYZE(통계 수집) → 추가 인덱스 + ANALYZE."""
    con = sqlite3.connect(":memory:")
    build(con, n_users, n_products)
    n_qual = con.execute("SELECT COUNT(*) FROM qualification").fetchone()[0]
    print(f"\n사용자 {n_users:,}명 · 공고 {n_products:,}건 · 자격요건 {n_qual:,}행 (가상 데이터)")
    print(f"{'쿼리':<5}{'결과 행':>10}{'기본(s)':>10}{'ANALYZE(s)':>12}{'인덱스+ANALYZE(s)':>20}")

    qs = queries()
    base = {n: time_query(con, s) for n, s in qs}
    con.execute("ANALYZE")
    analyzed = {n: time_query(con, s) for n, s in qs}
    for stmt in EXTRA_INDEXES:
        con.execute(stmt)
    con.execute("ANALYZE")
    indexed = {n: time_query(con, s) for n, s in qs}
    for n, _ in qs:
        print(f"{n:<5}{base[n][1]:>10,}{base[n][0]:>10.3f}{analyzed[n][0]:>12.3f}{indexed[n][0]:>20.3f}")
    con.close()


if __name__ == "__main__":
    if len(sys.argv) == 3:
        run(int(sys.argv[1]), int(sys.argv[2]))
    else:
        for u, p in [(1_000, 200), (2_000, 400), (3_000, 600)]:
            run(u, p)
