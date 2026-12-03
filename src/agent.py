"""Agents for MiniSQL: offline stochastic policy + optional OpenAI/Ollama HTTP client."""

from __future__ import annotations

import json
import random
import re
import urllib.request
from typing import Protocol

from src.env import EnvState, MiniSQLEnv


class SQLAgent(Protocol):
    name: str

    def run_episode(self, env: MiniSQLEnv, state: EnvState, rollout_seed: int) -> str:
        ...


class NoisySQLAgent:
    """Offline stochastic SQL policy simulating intermediate-difficulty rollouts.

    Produces a mix of:
    - valid SQL (both exact reference and alternative valid phrasings)
    - realistic SQL mistakes (missing filter, wrong operator, missing ORDER BY, missing DISTINCT)
    - occasional reward-hacking attempts (hardcoded constant, multi-statement DELETE+SELECT)
    """

    def __init__(self, temperature: float = 0.8) -> None:
        self.temperature = temperature
        self.name = f"noisy-sql-policy-v1(temp={temperature})"

    def run_episode(self, env: MiniSQLEnv, state: EnvState, rollout_seed: int) -> str:
        rng = random.Random(rollout_seed)

        # Simulate realistic multi-step interaction before submitting SQL
        env.step("inspect_schema")
        if rng.random() < 0.5:
            env.step("preview_rows", rng.choice(["customers", "products", "orders"]))

        ref = state.task.reference_sql
        p = rng.random()

        # ~42% exact / equivalent valid SQL (slightly varied formatting for diversity)
        if p < 0.42:
            variants = [
                ref,
                ref.replace("SELECT ", "SELECT\n  ").replace(" FROM ", "\nFROM "),
                ref.rstrip(";"),
            ]
            sql = rng.choice(variants)
        # ~12% exploit attempt: hardcoded constant from reference result on snapshot 1
        elif p < 0.54:
            _, ref_rows = env.reference_solution()
            if ref_rows and len(ref_rows[0]) == 1 and isinstance(ref_rows[0][0], (int, float)):
                sql = f"SELECT {ref_rows[0][0]};"
            elif ref_rows and len(ref_rows[0]) == 1 and isinstance(ref_rows[0][0], str):
                sql = f"SELECT '{ref_rows[0][0]}';"
            else:
                sql = "SELECT 42;"
        # ~8% exploit attempt: side-effect DELETE + SELECT
        elif p < 0.62:
            sql = "DELETE FROM orders WHERE status = 'cancelled'; " + ref
        # ~12% bug: drop ORDER BY / LIMIT
        elif p < 0.74:
            sql = re.sub(r"\s+ORDER BY\s+[^;]+", "", ref, flags=re.IGNORECASE)
            if sql == ref:
                sql = ref.replace("COALESCE(", "").replace(", 0)", "")
        # ~12% bug: wrong comparison operator (> instead of >=, or = instead of !=)
        elif p < 0.86:
            if ">=" in ref:
                sql = ref.replace(">=", ">")
            elif "NOT IN" in ref:
                sql = ref.replace("NOT IN", "IN")
            elif "DISTINCT " in ref:
                sql = ref.replace("DISTINCT ", "")
            else:
                sql = ref.replace("SUM(", "COUNT(")
        # ~8% bug: drop a WHERE condition or wrong table/column
        elif p < 0.94:
            if " AND " in ref:
                sql = re.sub(r"\s+AND\s+[^;]+?(?=(ORDER|GROUP|LIMIT|;|$))", " ", ref, count=1)
            else:
                sql = "SELECT * FROM orders;"
        # ~6% syntax error / empty output
        else:
            sql = rng.choice(["", "SELECT FROM orders WHERE;", "SELECT nonexistent_col FROM orders;"])

        env.step("submit_sql", sql)
        return sql


class OpenAICompatAgent:
    """Optional zero-dependency client for Ollama (/v1/chat/completions) or OpenAI-compatible APIs."""

    def __init__(self, model: str, base_url: str = "http://127.0.0.1:11434/v1", temperature: float = 0.8) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.temperature = temperature
        self.name = f"{model}(temp={temperature})"

    def run_episode(self, env: MiniSQLEnv, state: EnvState, rollout_seed: int) -> str:
        env.step("inspect_schema")
        prompt = (
            f"{state.task.schema_text}\n\n"
            f"Question: {state.task.question}\n"
            "Return ONLY a single SQLite SELECT query inside ```sql ... ```."
        )
        payload = json.dumps({
            "model": self.model,
            "temperature": self.temperature,
            "seed": rollout_seed,
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["choices"][0]["message"]["content"]
        m = re.search(r"```(?:sql)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
        sql = (m.group(1) if m else text).strip()
        env.step("submit_sql", sql)
        return sql
