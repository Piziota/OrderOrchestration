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

TABLES = ["suppliers", "supplier_materials", "buyers", "orders", "materials", "call_jobs", "quotes", "notes",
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

    async def upsert_many(self, table, rows):
        for row in rows:
            if not await self.update(table, row["id"], row):
                await self.insert(table, row)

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

    async def transition(self, table, id, expected, **fields):
        row = await self.get(table, id)
        if row and row["status"] == expected:
            return await self.update(table, id, fields)

    async def claim_call(self, limit):
        if len(await self.list("call_jobs", status="pending")) >= limit:
            return None
        for job in await self.list("call_jobs", status="queued"):
            if (await self.get("orders", job["order_id"]))["status"] == "calling":
                return await self.transition("call_jobs", job["id"], "queued",
                                             status="pending", started_at=now_iso())

    async def finish_call(self, job_id, status, quote):
        if await self.transition("call_jobs", job_id, "pending", status=status):
            if quote:
                await self.insert("quotes", quote)
            return True
        return False

    async def place(self, order_id, rows):
        if not await self.transition("orders", order_id, "awaiting_pick", status="ordered"):
            return False
        self.tables["purchase_orders"].extend(rows)
        return True

    async def ship_or_receive(self, order_id, po_id, expected, status, tx):
        if not await self.transition("purchase_orders", po_id, expected, status=status,
                                     status_tx_hash=tx):
            return False
        states = {p["status"] for p in await self.list("purchase_orders", order_id=order_id)}
        overall = "ordered" if "ordered" in states else "shipped" if "shipped" in states else "paid"
        await self.update("orders", order_id, {"status": overall})
        return True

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

    async def _req(self, method: str, table: str, params=None, json=None) -> Any:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.request(method, f"{self.base}/{table}", headers=self.headers,
                                params=params, json=json)
            r.raise_for_status()
            return r.json() if r.content else []

    async def upsert_many(self, table, rows):
        if not rows:
            return
        headers = {**self.headers, "Prefer": "resolution=merge-duplicates,return=minimal"}
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(f"{self.base}/{table}", params={"on_conflict": "id"},
                                         headers=headers, json=rows)
            response.raise_for_status()

    async def insert(self, table: str, row: dict) -> dict:
        return (await self._req("POST", table, json=row))[0]

    async def update(self, table: str, id: str, fields: dict) -> Optional[dict]:
        rows = await self._req("PATCH", table, params={"id": f"eq.{id}"}, json=fields)
        return rows[0] if rows else None

    async def transition(self, table, id, expected, **fields):
        rows = await self._req("PATCH", table, params={"id": f"eq.{id}", "status": f"eq.{expected}"},
                               json=fields)
        return rows[0] if rows else None

    async def claim_call(self, limit):
        return await self._req("POST", "rpc/claim_call", json={"capacity": limit})

    async def finish_call(self, job_id, status, quote):
        return await self._req("POST", "rpc/finish_call", json={
            "job": job_id, "outcome": status, "offer": quote})

    async def place(self, order_id, rows):
        return await self._req("POST", "rpc/place_batch", json={"oid": order_id, "items": rows})

    async def ship_or_receive(self, order_id, po_id, expected, status, tx):
        return await self._req("POST", "rpc/advance_po", json={
            "oid": order_id, "pid": po_id, "expected": expected, "target": status, "tx": tx})

    async def get(self, table: str, id: str) -> Optional[dict]:
        rows = await self._req("GET", table, params={"id": f"eq.{id}", "select": "*"})
        return rows[0] if rows else None

    async def list(self, table: str, **filters: Any) -> list[dict]:
        # eq. takes the raw value (httpx URL-encodes it). Do not wrap in quotes:
        # PostgREST would then match the quote characters too.
        params = {"select": "*", **{k: f"eq.{v}" for k, v in filters.items()}}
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
if bool(settings.directory_url) != bool(settings.directory_key):
    raise ValueError("Configure both supplier database settings or leave both empty")
if settings.directory_url:
    directory = SupabaseStore(settings.directory_url, settings.directory_key)
elif isinstance(store, MemoryStore):
    directory = store
else:
    # Never infer the write destination from a Vercel integration.
    directory = MemoryStore()


async def log(actor: str, actor_type: str, action: str, order_id: Optional[str] = None) -> None:
    """Write one row to the activity feed. Every step calls this."""
    await store.insert("activity", {
        "actor": actor, "actor_type": actor_type, "order_id": order_id,
        "action": action, "created_at": now_iso(),
    })
