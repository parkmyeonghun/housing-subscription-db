"""스키마 → 기준 데이터 → 샘플 데이터 → 뷰를 순서대로 적재한 뒤 05_queries.sql의 쿼리를 모두 실행한다.

사용법:  python scripts/run_demo.py
"""
import sqlite3
from pathlib import Path

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
SETUP = ["01_schema.sql", "02_reference_data.sql", "03_sample_data.sql", "04_views.sql"]


def main() -> None:
    con = sqlite3.connect(":memory:")
    for name in SETUP:
        con.executescript((SQL_DIR / name).read_text(encoding="utf-8"))

    blocks = (SQL_DIR / "05_queries.sql").read_text(encoding="utf-8").split("-- Q")[1:]
    for block in blocks:
        lines = block.splitlines()
        title = "Q" + lines[0].strip()
        sql = "\n".join(l for l in lines[1:] if not l.strip().startswith("--"))
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
        print(f"\n{title}  ({len(rows)} rows)")
        print(" | ".join(cols))
        for row in rows:
            print(" | ".join(str(v) for v in row))


if __name__ == "__main__":
    main()
