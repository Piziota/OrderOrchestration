"""Storage. Two backends with the same five methods:

- MemoryStore: a dict in RAM. Used when SUPABASE_URL is empty (local dev, tests).
  It is lost on restart and does NOT work on serverless hosting.
- SupabaseStore: Supabase Postgres through its REST API. Tables are in
  supabase/schema.sql.

Rows are plain JSON-ready dicts. Agents never talk to each other directly;
they write rows here and the next step reads them.
"""

from __future__ import annotations

import itertools
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from .config import settings

TABLES = ["buyers", "orders", "materials", "call_jobs", "quotes", "notes",
          "purchase_orders", "overlap_alerts", "activity"]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class MemoryStore:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.tables: dict[str, list[dict]] = {t: [] for t in TABLES}
        self._activity_ids = itertools.count(1)
        self.seed()

    def seed(self) -> None:
        for b in SEED_BUYERS:
            self.tables["buyers"].append(dict(b))

    async def insert(self, table: str, row: dict) -> dict:
        row = dict(row)
        if table == "activity" and "id" not in row:
            row["id"] = next(self._activity_ids)
        self.tables[table].append(row)
        return row

    async def update(self, table: str, id: str, fields: dict) -> Optional[dict]:
        for row in self.tables[table]:
            if row["id"] == id:
                row.update(fields)
                return row
        return None

    async def get(self, table: str, id: str) -> Optional[dict]:
        return next((r for r in self.tables[table] if r["id"] == id), None)

    async def list(self, table: str, **filters: Any) -> list[dict]:
        return [r for r in self.tables[table]
                if all(r.get(k) == v for k, v in filters.items())]


class SupabaseStore:
    def __init__(self, url: str, key: str) -> None:
        self.base = url.rstrip("/") + "/rest/v1"
        self.headers = {
            "apikey": key,
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }
        if key.startswith("eyJ"):  # legacy JWT service_role key; new sb_secret_ keys go in apikey only
            self.headers["Authorization"] = f"Bearer {key}"

    async def _req(self, method: str, table: str, params=None, json=None) -> list[dict]:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.request(method, f"{self.base}/{table}", headers=self.headers,
                                params=params, json=json)
            r.raise_for_status()
            return r.json() if r.content else []

    async def insert(self, table: str, row: dict) -> dict:
        return (await self._req("POST", table, json=row))[0]

    async def update(self, table: str, id: str, fields: dict) -> Optional[dict]:
        rows = await self._req("PATCH", table, params={"id": f"eq.{id}"}, json=fields)
        return rows[0] if rows else None

    async def get(self, table: str, id: str) -> Optional[dict]:
        rows = await self._req("GET", table, params={"id": f"eq.{id}", "select": "*"})
        return rows[0] if rows else None

    async def list(self, table: str, **filters: Any) -> list[dict]:
        def q(v: Any) -> str:  # quote strings so names with commas or brackets work
            return f'eq."{v}"' if isinstance(v, str) else f"eq.{v}"
        params = {"select": "*", **{k: q(v) for k, v in filters.items()}}
        return await self._req("GET", table, params=params)


SEED_BUYERS = [
    {"id": "buyer-a", "name": "Buyer A"},
    {"id": "buyer-b", "name": "Buyer B"},
    {"id": "buyer-c", "name": "Buyer C"},
    {"id": "buyer-d", "name": "Buyer D"},
]


def make_store():
    if settings.supabase_url and settings.supabase_service_key:
        return SupabaseStore(settings.supabase_url, settings.supabase_service_key)
    return MemoryStore()


store = make_store()


async def log(actor: str, actor_type: str, action: str, order_id: Optional[str] = None) -> None:
    """Write one row to the activity feed. Every step calls this."""
    await store.insert("activity", {
        "actor": actor, "actor_type": actor_type, "order_id": order_id,
        "action": action, "created_at": now_iso(),
    })
