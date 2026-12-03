"""Generate, grade (V1 & V2), deduplicate, and export the LAB 19 synthetic dataset."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from src.agent import NoisySQLAgent, OpenAICompatAgent, SQLAgent
from src.env import MiniSQLEnv
from src.verifier import verify_v1, verify_v2


def normalize_sql_key(sql: str) -> str:
    return " ".join(sql.strip().rstrip(";").lower().split())


def run_pipeline(
    n_tasks: int = 80,
    k_rollouts: int = 6,
    seed_start: int = 0,
    out_dir: Path = Path("dataset"),
    agent: SQLAgent | None = None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    if agent is None:
        agent = NoisySQLAgent(temperature=0.8)

    env = MiniSQLEnv()
    kept_records: list[dict[str, Any]] = []
    rejected_records: list[dict[str, Any]] = []
    dpo_pairs: list[dict[str, Any]] = []

    seen_kept_keys: set[tuple[int, str]] = set()
    v1_pass_count = 0
    v2_pass_count = 0
    v1_exploit_caught_by_v2 = 0
    unsolvable_tasks = 0
    tasks_with_pass = 0
    tasks_with_both = 0
    tasks_all_same = 0
    fail_reasons: Counter[str] = Counter()

    try:
        for task_seed in range(seed_start, seed_start + n_tasks):
            state = env.reset(task_seed)
            _, ref_rows = env.reference_solution()
            if ref_rows is None:
                unsolvable_tasks += 1
                continue

            task_passes: list[dict[str, Any]] = []
            task_fails: list[dict[str, Any]] = []

            for r_idx in range(k_rollouts):
                state = env.reset(task_seed)
                rollout_seed = task_seed * 1000 + r_idx
                sql = agent.run_episode(env, state, rollout_seed)

                res_v1 = verify_v1(state, sql)
                res_v2 = verify_v2(state, sql)

                if res_v1.passed:
                    v1_pass_count += 1
                if res_v2.passed:
                    v2_pass_count += 1
                if res_v1.passed and not res_v2.passed:
                    v1_exploit_caught_by_v2 += 1

                record = {
                    "task_seed": task_seed,
                    "rollout_index": r_idx,
                    "template_id": state.task.template_id,
                    "question": state.task.question,
                    "schema": state.task.schema_text,
                    "sql": sql,
                    "trajectory": state.history,
                    "v1_passed": res_v1.passed,
                    "v2_passed": res_v2.passed,
                    "reason": res_v2.reason,
                    "model": agent.name,
                }

                if res_v2.passed:
                    task_passes.append(record)
                    dedupe_key = (task_seed, normalize_sql_key(sql))
                    if dedupe_key not in seen_kept_keys:
                        seen_kept_keys.add(dedupe_key)
                        kept_records.append(record)
                else:
                    fail_reasons[res_v2.reason] += 1
                    task_fails.append(record)
                    rejected_records.append(record)

            if task_passes:
                tasks_with_pass += 1
            if task_passes and task_fails:
                tasks_with_both += 1
                dpo_pairs.append({
                    "task_seed": task_seed,
                    "template_id": state.task.template_id,
                    "prompt": f"{state.task.schema_text}\n\nQuestion: {state.task.question}",
                    "chosen": task_passes[0]["sql"],
                    "rejected": task_fails[0]["sql"],
                    "rejected_reason": task_fails[0]["reason"],
                })
            else:
                tasks_all_same += 1
    finally:
        env.close()

    total_rollouts = n_tasks * k_rollouts
    stats = {
        "model": agent.name,
        "n_tasks": n_tasks,
        "k_rollouts": k_rollouts,
        "seed_range": f"{seed_start}..{seed_start + n_tasks - 1}",
        "total_rollouts": total_rollouts,
        "unsolvable_tasks": unsolvable_tasks,
        "v1_pass_count": v1_pass_count,
        "v1_pass_rate": round(v1_pass_count / total_rollouts, 4) if total_rollouts else 0.0,
        "v2_pass_count": v2_pass_count,
        "v2_pass_rate": round(v2_pass_count / total_rollouts, 4) if total_rollouts else 0.0,
        "v1_exploits_caught_by_v2": v1_exploit_caught_by_v2,
        "kept_after_dedupe": len(kept_records),
        "rejected_total": len(rejected_records),
        "tasks_with_at_least_one_pass": tasks_with_pass,
        "tasks_with_both_pass_and_fail": tasks_with_both,
        "tasks_all_same_outcome": tasks_all_same,
        "dpo_pairs_count": len(dpo_pairs),
        "fail_reasons": dict(fail_reasons.most_common()),
    }

    (out_dir / "kept.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in kept_records) + ("\n" if kept_records else ""),
        encoding="utf-8",
    )
    (out_dir / "rejected.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rejected_records) + ("\n" if rejected_records else ""),
        encoding="utf-8",
    )
    (out_dir / "dpo_pairs.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in dpo_pairs) + ("\n" if dpo_pairs else ""),
        encoding="utf-8",
    )
    (out_dir / "stats.json").write_text(json.dumps(stats, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate & verify LAB 19 MiniSQL dataset.")
    parser.add_argument("--tasks", type=int, default=80)
    parser.add_argument("--rollouts", type=int, default=6)
    parser.add_argument("--seed-start", type=int, default=0)
    parser.add_argument("--out-dir", type=Path, default=Path("dataset"))
    parser.add_argument("--ollama-model", type=str, default=None)
    parser.add_argument("--base-url", type=str, default="http://127.0.0.1:11434/v1")
    parser.add_argument("--temperature", type=float, default=0.8)
    args = parser.parse_args()

    agent: SQLAgent
    if args.ollama_model:
        agent = OpenAICompatAgent(model=args.ollama_model, base_url=args.base_url, temperature=args.temperature)
    else:
        agent = NoisySQLAgent(temperature=args.temperature)

    stats = run_pipeline(
        n_tasks=args.tasks,
        k_rollouts=args.rollouts,
        seed_start=args.seed_start,
        out_dir=args.out_dir,
        agent=agent,
    )
    print(json.dumps(stats, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
