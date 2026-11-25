#!/usr/bin/env python3
"""Show the database planner choices for brief recovery and analysis queue scans."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import text

from backend.db import engine


QUERIES = (
    ("brief recovery", "SELECT id FROM brief_jobs WHERE status='RUNNING' AND updated < :cutoff"),
    (
        "comment analysis queue",
        "SELECT id FROM comments WHERE status='PENDING_ANALYSIS' AND analysis_next_attempt <= :now "
        "ORDER BY analysis_next_attempt, created, id LIMIT 10",
    ),
)


def main():
    dialect = engine.dialect.name
    with engine.connect() as connection:
        for name, query in QUERIES:
            statement = ("EXPLAIN QUERY PLAN " if dialect == "sqlite" else "EXPLAIN ") + query
            plan = connection.execute(text(statement), {"cutoff": 0, "now": 0})
            print(f"[{name}] ({dialect})")
            for row in plan:
                print(" | ".join(str(value) for value in row))
    pool_size = engine.pool.size() if hasattr(engine.pool, "size") else "n/a"
    max_overflow = engine.pool._max_overflow if hasattr(engine.pool, "_max_overflow") else "n/a"
    print(f"Configured pool: size={pool_size}, overflow={max_overflow}")


if __name__ == "__main__":
    main()
