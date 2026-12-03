"""Tests for MiniSQLEnv determinism, actions, and reference solutions."""

from src.env import MiniSQLEnv
from src.verifier import verify_v2


def test_reset_determinism() -> None:
    env1 = MiniSQLEnv()
    env2 = MiniSQLEnv()
    try:
        s1 = env1.reset(42)
        s2 = env2.reset(42)
        assert s1.task == s2.task
        assert env1.reference_solution() == env2.reference_solution()
    finally:
        env1.close()
        env2.close()


def test_step_actions_and_max_steps() -> None:
    env = MiniSQLEnv(max_steps=2)
    try:
        env.reset(1)
        obs1 = env.step("inspect_schema")
        assert "customers" in obs1["observation"]
        assert not env.state.done

        obs2 = env.step("preview_rows", "orders")
        assert len(obs2["observation"]) == 3
        assert env.state.done
    finally:
        env.close()


def test_reference_solutions_pass_v2_across_seeds() -> None:
    env = MiniSQLEnv()
    try:
        for seed in range(60):
            state = env.reset(seed)
            ref_sql, _ = env.reference_solution()
            res = verify_v2(state, ref_sql)
            assert res.passed, f"Seed {seed} ({state.task.template_id}) failed: {res.reason}"
    finally:
        env.close()
