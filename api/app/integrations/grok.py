"""Grok (xAI) client. Three jobs: plan materials, find suppliers, rank quotes.

MOCK_GROK=true returns deterministic fake data so the flow runs offline.

Real mode uses the xAI chat completions endpoint (OpenAI-compatible) and asks
for a JSON object back. TODO(grok-stream): confirm the current model name and
how to enable web search for find_suppliers in the xAI docs
(https://docs.x.ai) and wire it into `_chat(..., search=True)`.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from ..config import settings

# ---------------------------------------------------------------- prompts
# Agents: edit prompts here, keep the JSON shape exactly as described.

PLAN_PROMPT = """You are the planning agent of a manufacturing buyer.
Turn the customer order into the raw materials needed to make it.
Return JSON: {"materials": [{"name": str, "canonical_name": str, "qty": number,
"unit": str}]}
canonical_name: lowercase, generic, no brand, e.g. "steel sheet 2mm".
Return 2 to 6 materials. Quantities must match the order size."""

SEARCH_PROMPT = """You are a sourcing agent. Find real suppliers near the given
location for the given material. Return JSON: {"suppliers": [{"name": str,
"phone": str, "location": str, "source_url": str}]} with up to {n} suppliers.
Only include suppliers that sell this material. Prefer suppliers within 100 km."""

RANK_PROMPT = """You compare supplier quotes for one material. Rank them, best
first, using: total price, delivery date versus the needed-by date, payment
terms, and the team's notes about suppliers. Quotes with no price go last.
Return JSON: {"ranking": [{"quote_id": str, "rank": int, "reason": str}]}
reason: one short sentence."""


async def _chat(system: str, user: str, search: bool = False) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": settings.grok_model,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
        "response_format": {"type": "json_object"},
        "temperature": 0.2,
    }
    # TODO(grok-stream): add the xAI web search option to `body` when search=True.
    async with httpx.AsyncClient(timeout=90) as c:
        r = await c.post(f"{settings.xai_base_url}/chat/completions",
                         headers={"Authorization": f"Bearer {settings.xai_api_key}"},
                         json=body)
        r.raise_for_status()
        content = r.json()["choices"][0]["message"]["content"]
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        # One retry with the error in the prompt (see docs/SYSTEM_DESIGN.md, risks)
        return await _chat(system + "\nReturn ONLY valid JSON.", user, search)


# ---------------------------------------------------------------- public API

async def plan_materials(order: dict) -> list[dict]:
    if settings.mock_grok:
        return _mock_plan(order)
    data = await _chat(PLAN_PROMPT, json.dumps({
        "customer": order["customer"], "product": order["product"],
        "quantity": order["quantity"], "due_date": order["due_date"]}))
    return data["materials"]


async def find_suppliers(material: dict, location: str) -> list[dict]:
    n = settings.suppliers_per_material
    if settings.mock_grok:
        return _mock_suppliers(material, n)
    data = await _chat(SEARCH_PROMPT.replace("{n}", str(n)), json.dumps({
        "material": material["name"], "qty": material["qty"], "unit": material["unit"],
        "location": location}), search=True)
    return data["suppliers"][:n]


async def rank_quotes(material: dict, quotes: list[dict], notes: list[dict]) -> list[dict]:
    if settings.mock_grok:
        return _mock_rank(material, quotes, notes)
    data = await _chat(RANK_PROMPT, json.dumps({
        "material": material, "quotes": quotes,
        "notes": [{"supplier": n.get("supplier"), "body": n["body"]} for n in notes]},
        default=str))
    return data["ranking"]


# ---------------------------------------------------------------- mocks

_MOCK_BOM = [
    ("Steel sheet 2 mm", "steel sheet 2mm", 7.0, "kg"),
    ("Aluminium profile 40x40", "aluminium profile 40x40", 1.2, "m"),
    ("M8 bolts, zinc plated", "m8 bolt zinc", 8.0, "pcs"),
]


def _mock_plan(order: dict) -> list[dict]:
    q = float(order["quantity"])
    return [{"name": n, "canonical_name": c, "qty": round(per * q, 1), "unit": u}
            for n, c, per, u in _MOCK_BOM]


def _mock_suppliers(material: dict, n: int) -> list[dict]:
    names = ["Donau Metall GmbH", "Wiener Stahlhandel", "Alpen Industriebedarf",
             "Graz Metal Supply", "Linz Werkstoffe"]
    return [{"name": names[i], "phone": f"+4310000000{i}", "location": "Vienna, Austria",
             "source_url": "https://example.com/mock"} for i in range(n)]


def _mock_rank(material: dict, quotes: list[dict], notes: list[dict]) -> list[dict]:
    flagged = {n.get("supplier") for n in notes}

    def score(q: dict) -> float:
        if q.get("unit_price_eur") is None:
            return 1e9
        s = q["unit_price_eur"] * float(material["qty"]) + 5 * (q.get("lead_time_days") or 30)
        return s * (1.15 if q["supplier"] in flagged else 1.0)

    ordered = sorted(quotes, key=score)
    return [{"quote_id": q["id"], "rank": i + 1,
             "reason": ("No price given" if q.get("unit_price_eur") is None else
                        f"EUR {q['unit_price_eur']}/{material['unit']}, "
                        f"{q.get('lead_time_days')} days lead time"
                        + (", team note on this supplier" if q["supplier"] in flagged else ""))}
            for i, q in enumerate(ordered)]
