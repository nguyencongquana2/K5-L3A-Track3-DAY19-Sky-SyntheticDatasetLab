"""MiniSQL Environment: deterministic SQLite tasks with reset, step, and reference solutions."""

from __future__ import annotations

import random
import sqlite3
from dataclasses import dataclass, field
from typing import Any


SCHEMA_SQL = """
CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    tier TEXT NOT NULL
);

CREATE TABLE products (
    product_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price INTEGER NOT NULL
);

CREATE TABLE orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    status TEXT NOT NULL,
    order_month INTEGER NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id),
    FOREIGN KEY (product_id) REFERENCES products(product_id)
);
"""

CITIES = ["Hanoi", "HCM", "Danang", "Hue"]
TIERS = ["bronze", "silver", "gold"]
CATEGORIES = ["electronics", "books", "office", "home"]
STATUSES = ["paid", "pending", "cancelled"]
FIRST_NAMES = ["An", "Binh", "Chi", "Dung", "Giang", "Ha", "Khanh", "Linh", "Minh", "Nam", "Phuong", "Quang"]
PRODUCT_PREFIXES = ["Pro", "Lite", "Max", "Mini", "Smart", "Eco"]
PRODUCT_NOUNS = ["Mouse", "Lamp", "Desk", "Notebook", "Keyboard", "Headset", "Chair", "Stand"]


@dataclass
class TaskSpec:
    seed: int
    template_id: str
    question: str
    reference_sql: str
    ordered: bool
    schema_text: str


@dataclass
class EnvState:
    seed: int
    task: TaskSpec
    steps_taken: int = 0
    max_steps: int = 4
    history: list[dict[str, Any]] = field(default_factory=list)
    done: bool = False
    submitted_sql: str | None = None


def build_database(seed: int) -> sqlite3.Connection:
    """Create and populate a deterministic in-memory SQLite database from `seed`."""
    rng = random.Random(seed)
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA_SQL)

    n_customers = 12
    for cid in range(1, n_customers + 1):
        name = f"{rng.choice(FIRST_NAMES)}_{cid}"
        city = rng.choice(CITIES)
        tier = rng.choice(TIERS)
        conn.execute(
            "INSERT INTO customers (customer_id, name, city, tier) VALUES (?, ?, ?, ?)",
            (cid, name, city, tier),
        )

    n_products = 10
    for pid in range(1, n_products + 1):
        pname = f"{rng.choice(PRODUCT_PREFIXES)} {rng.choice(PRODUCT_NOUNS)} {pid}"
        cat = rng.choice(CATEGORIES)
        price = rng.randint(2, 40) * 10
        conn.execute(
            "INSERT INTO products (product_id, name, category, price) VALUES (?, ?, ?, ?)",
            (pid, pname, cat, price),
        )

    n_orders = 36
    for oid in range(1, n_orders + 1):
        cid = rng.randint(1, n_customers)
        pid = rng.randint(1, n_products)
        qty = rng.randint(1, 5)
        status = rng.choices(STATUSES, weights=[0.6, 0.25, 0.15])[0]
        month = rng.randint(1, 6)
        conn.execute(
            "INSERT INTO orders (order_id, customer_id, product_id, quantity, status, order_month) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (oid, cid, pid, qty, status, month),
        )

    conn.commit()
    return conn


def _make_task(seed: int) -> TaskSpec:
    """Generate a deterministic task + reference SQL from `seed`."""
    rng = random.Random(seed * 7919 + 17)
    template_idx = seed % 6
    city = rng.choice(CITIES)
    tier = rng.choice(TIERS)
    category = rng.choice(CATEGORIES)
    status = rng.choice(["paid", "pending"])
    min_qty = rng.randint(2, 4)
    min_price = rng.randint(5, 20) * 10
    month_cutoff = rng.randint(2, 5)
    top_k = rng.randint(2, 4)

    schema_text = (
        "Tables:\n"
        "- customers(customer_id, name, city, tier)\n"
        "- products(product_id, name, category, price)\n"
        "- orders(order_id, customer_id, product_id, quantity, status, order_month)"
    )

    if template_idx == 0:
        question = (
            f"Find the total revenue (SUM(quantity * price)) of '{status}' orders "
            f"for products in category '{category}'."
        )
        ref_sql = (
            "SELECT COALESCE(SUM(o.quantity * p.price), 0) AS total_revenue "
            "FROM orders o JOIN products p ON o.product_id = p.product_id "
            f"WHERE o.status = '{status}' AND p.category = '{category}';"
        )
        return TaskSpec(seed, "revenue_by_category_status", question, ref_sql, False, schema_text)

    if template_idx == 1:
        question = (
            f"List the names of customers in '{city}' with tier '{tier}' who placed at least one "
            f"'{status}' order, sorted alphabetically by customer name."
        )
        ref_sql = (
            "SELECT DISTINCT c.name "
            "FROM customers c JOIN orders o ON c.customer_id = o.customer_id "
            f"WHERE c.city = '{city}' AND c.tier = '{tier}' AND o.status = '{status}' "
            "ORDER BY c.name ASC;"
        )
        return TaskSpec(seed, "customers_city_tier_status", question, ref_sql, True, schema_text)

    if template_idx == 2:
        question = (
            f"Count the number of '{status}' orders with quantity >= {min_qty} "
            f"placed in order_month >= {month_cutoff}."
        )
        ref_sql = (
            "SELECT COUNT(*) AS order_count "
            "FROM orders "
            f"WHERE status = '{status}' AND quantity >= {min_qty} AND order_month >= {month_cutoff};"
        )
        return TaskSpec(seed, "count_orders_qty_month", question, ref_sql, False, schema_text)

    if template_idx == 3:
        question = (
            f"Find the top {top_k} products by total quantity sold in '{status}' orders. "
            "Return product name and total quantity, ordered by total quantity DESC, name ASC."
        )
        ref_sql = (
            "SELECT p.name, SUM(o.quantity) AS total_qty "
            "FROM orders o JOIN products p ON o.product_id = p.product_id "
            f"WHERE o.status = '{status}' "
            "GROUP BY p.product_id, p.name "
            "ORDER BY total_qty DESC, p.name ASC "
            f"LIMIT {top_k};"
        )
        return TaskSpec(seed, "top_k_products", question, ref_sql, True, schema_text)

    if template_idx == 4:
        question = (
            f"Calculate total spending (SUM(o.quantity * p.price)) per city for '{status}' orders "
            f"of products with price >= {min_price}, ordered by city ASC."
        )
        ref_sql = (
            "SELECT c.city, SUM(o.quantity * p.price) AS city_spend "
            "FROM orders o "
            "JOIN customers c ON o.customer_id = c.customer_id "
            "JOIN products p ON o.product_id = p.product_id "
            f"WHERE o.status = '{status}' AND p.price >= {min_price} "
            "GROUP BY c.city "
            "ORDER BY c.city ASC;"
        )
        return TaskSpec(seed, "spend_per_city", question, ref_sql, True, schema_text)

    question = (
        f"List distinct product names in category '{category}' that have never appeared in any "
        f"'{status}' order, sorted alphabetically."
    )
    ref_sql = (
        "SELECT p.name "
        "FROM products p "
        f"WHERE p.category = '{category}' AND p.product_id NOT IN ("
        f"SELECT o.product_id FROM orders o WHERE o.status = '{status}'"
        ") ORDER BY p.name ASC;"
    )
    return TaskSpec(seed, "products_never_ordered_status", question, ref_sql, True, schema_text)


class MiniSQLEnv:
    """A minimal Gym-style environment for SQL synthesis over SQLite."""

    ACTIONS = ("inspect_schema", "preview_rows", "submit_sql")

    def __init__(self, max_steps: int = 4) -> None:
        self.max_steps = max_steps
        self.state: EnvState | None = None
        self.conn: sqlite3.Connection | None = None

    def reset(self, seed: int) -> EnvState:
        """Reset environment to a deterministic task and fresh DB for `seed`."""
        if self.conn is not None:
            self.conn.close()
        self.conn = build_database(seed)
        task = _make_task(seed)
        self.state = EnvState(seed=seed, task=task, max_steps=self.max_steps)
        return self.state

    def step(self, action_type: str, payload: str = "") -> dict[str, Any]:
        """Execute one agent action and return observation + done flag."""
        if self.state is None or self.conn is None:
            raise RuntimeError("Call reset(seed) before step().")
        if self.state.done:
            raise RuntimeError("Episode is already done. Call reset(seed).")

        self.state.steps_taken += 1
        obs: dict[str, Any] = {"step": self.state.steps_taken, "action": action_type}

        if action_type == "inspect_schema":
            obs["observation"] = self.state.task.schema_text
        elif action_type == "preview_rows":
            table = payload.strip()
            if table not in {"customers", "products", "orders"}:
                obs["observation"] = "ERROR: unknown table"
            else:
                rows = self.conn.execute(f"SELECT * FROM {table} LIMIT 3").fetchall()
                obs["observation"] = rows
        elif action_type == "submit_sql":
            self.state.submitted_sql = payload
            self.state.done = True
            obs["observation"] = "SQL submitted."
        else:
            obs["observation"] = f"ERROR: invalid action '{action_type}'"

        if self.state.steps_taken >= self.state.max_steps and not self.state.done:
            self.state.done = True
            obs["truncated"] = True

        self.state.history.append({"action": action_type, "payload": payload, "obs": obs["observation"]})
        return obs

    def reference_solution(self) -> tuple[str, list[tuple[Any, ...]]]:
        """Return the reference SQL and its execution result on the current DB."""
        if self.state is None or self.conn is None:
            raise RuntimeError("Call reset(seed) before reference_solution().")
        rows = self.conn.execute(self.state.task.reference_sql).fetchall()
        return self.state.task.reference_sql, rows

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None
