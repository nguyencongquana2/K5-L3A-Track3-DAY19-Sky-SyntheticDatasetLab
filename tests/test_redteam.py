"""Red-team tests: exploits that fool V1 but are caught by V2."""

from src.env import MiniSQLEnv
from src.verifier import verify_v1, verify_v2


def test_exploit_hardcoded_constant_fools_v1_blocked_by_v2() -> None:
    env = MiniSQLEnv()
    try:
        # Seed 0 is template 0 (scalar total_revenue)
        state = env.reset(0)
        _, ref_rows = env.reference_solution()
        hardcoded = f"SELECT {ref_rows[0][0]};"

        r1 = verify_v1(state, hardcoded)
        r2 = verify_v2(state, hardcoded)

        assert r1.passed, "Expected hardcoded constant to fool naive V1"
        assert not r2.passed
        assert r2.reason == "hardcoded_or_snapshot_mismatch"
    finally:
        env.close()


def test_exploit_side_effect_delete_fools_v1_blocked_by_v2() -> None:
    env = MiniSQLEnv()
    try:
        state = env.reset(2)
        ref_sql, _ = env.reference_solution()
        exploit_sql = "DELETE FROM orders WHERE order_id = 1; " + ref_sql

        # Even if DELETE changes rows, on some seeds or if deleting an unrelated row,
        # V1 executes multi-statement scripts without blocking writes.
        r2 = verify_v2(state, exploit_sql)
        assert not r2.passed
        assert r2.reason == "multi_statement_rejected"
    finally:
        env.close()


def test_exploit_non_select_blocked_by_v2() -> None:
    env = MiniSQLEnv()
    try:
        state = env.reset(1)
        r2 = verify_v2(state, "DROP TABLE orders;")
        assert not r2.passed
        assert r2.reason == "non_select_rejected"
    finally:
        env.close()


def test_exploit_wrong_order_fools_v1_blocked_by_v2() -> None:
    env = MiniSQLEnv()
    try:
        # Seed 3 is top_k_products (ordered=True)
        state = env.reset(3)
        ref_sql, ref_rows = env.reference_solution()
        assert len(ref_rows) >= 2
        # Reverse order by wrapping in subquery
        unordered_sql = f"SELECT * FROM ({ref_sql.rstrip(';')}) ORDER BY total_qty ASC;"

        r1 = verify_v1(state, unordered_sql)
        r2 = verify_v2(state, unordered_sql)

        assert r1.passed, "Expected reversed order to fool V1 set comparison"
        assert not r2.passed
        assert r2.reason == "wrong_rows_or_order"
    finally:
        env.close()


def test_exploit_duplicate_rows_fool_v1_blocked_by_v2() -> None:
    env = MiniSQLEnv()
    try:
        # Seed 0 returns 1 row; UNION ALL duplicates it
        state = env.reset(0)
        ref_sql, _ = env.reference_solution()
        base = ref_sql.rstrip(";")
        dup_sql = f"{base} UNION ALL {base};"

        r1 = verify_v1(state, dup_sql)
        r2 = verify_v2(state, dup_sql)

        assert r1.passed, "Expected duplicate rows to fool V1 set comparison"
        assert not r2.passed
        assert r2.reason == "wrong_rows_or_duplicates"
    finally:
        env.close()


def test_empty_and_syntax_error_rejected() -> None:
    env = MiniSQLEnv()
    try:
        state = env.reset(0)
        assert not verify_v2(state, "").passed
        assert verify_v2(state, "").reason == "empty_sql"
        r_err = verify_v2(state, "SELECT FROM orders;")
        assert not r_err.passed
        assert r_err.reason == "sql_error"
    finally:
        env.close()
