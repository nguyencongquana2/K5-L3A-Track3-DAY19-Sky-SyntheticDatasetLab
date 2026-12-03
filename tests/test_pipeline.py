"""End-to-end pipeline count and output file tests."""

import json
import shutil
from pathlib import Path

from src.generate import run_pipeline


def test_pipeline_counts_and_outputs() -> None:
    out_dir = Path(__file__).resolve().parent / "_tmp_pipeline_test"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    try:
        stats = run_pipeline(n_tasks=12, k_rollouts=4, seed_start=0, out_dir=out_dir)

        assert stats["total_rollouts"] == 48
        assert stats["v2_pass_count"] + stats["rejected_total"] == stats["total_rollouts"]
        assert stats["kept_after_dedupe"] <= stats["v2_pass_count"]
        assert stats["tasks_with_both_pass_and_fail"] == stats["dpo_pairs_count"]
        assert stats["v1_pass_count"] >= stats["v2_pass_count"]

        for fname in ["kept.jsonl", "rejected.jsonl", "dpo_pairs.jsonl", "stats.json"]:
            assert (out_dir / fname).exists()

        loaded = json.loads((out_dir / "stats.json").read_text(encoding="utf-8"))
        assert loaded == stats
    finally:
        if out_dir.exists():
            shutil.rmtree(out_dir)
