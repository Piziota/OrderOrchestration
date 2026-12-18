"""The agent pipeline: every step from order in to payment released.

Order statuses move: new -> planning -> sourcing -> awaiting_approval ->
calling -> comparing -> awaiting_pick -> ordered -> shipped -> delivered -> paid.

Nothing is called before a human approves the supplier lists (see AGENTS.md,
"How the product's agents work together").

Each step reads rows from the store, does its work, writes rows back and logs
one activity line. See docs/SYSTEM_DESIGN.md, section "End-to-end flow".
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from ..config import settings
from ..integrations import avalanche, grok, mazed
from ..store import log, now_iso, store


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def set_order_status(order_id: str, status: str) -> None:
    await store.update("orders", order_id, {"status": status})
    await log("system", "agent", f"Order status: {status}", order_id)


# ------------------------------------------------------------ 1. plan + 2. find suppliers

def _err(e: Exception) -> str:
    return f"{type(e).__name__}: {str(e)[:300]}" if str(e) else type(e).__name__


async def run_order(order_id: str) -> None:
    """Plan, then source every material in this one call. Used by tests and
    POST /orders/{id}/source. The dashboard instead calls plan_order and then
    source_material once per material, so each search gets its own time limit."""
    if await plan_order(order_id):
        mats = await store.list("materials", order_id=order_id)
        await asyncio.gather(*(source_material(order_id, m["id"]) for m in mats))


async def plan_order(order_id: str) -> bool:
    """Master agent: split the order into materials, each with its own spec and
    brief. Leaves the order at `sourcing`. Returns False if planning failed."""
    order = await store.get("orders", order_id)
    await set_order_status(order_id, "planning")
    try:
        planned = await grok.plan_materials(order)
    except Exception as e:  # noqa: BLE001 - surface any agent failure to the buyer
        print(f"plan_order {order_id} failed: {e!r}")
        await log("Master agent", "agent", f"Planning failed: {_err(e)}", order_id)
        await set_order_status(order_id, "failed")
        return False

    for m in planned:
        await store.insert("materials", {
            "id": new_id("mat"), "order_id": order_id, "name": m["name"],
            "canonical_name": m["canonical_name"].strip().lower(),
            "qty": float(m["qty"]), "unit": m["unit"], "needed_by": order["due_date"],
            "spec": m.get("spec"), "search_brief": m.get("search_brief"),
            "suppliers": [], "sourcing_status": "pending", "sourcing_started_at": None,
            "ranking": None, "recommended_quote_id": None})
    await log("Master agent", "agent",
              f"Planned {len(planned)} materials, one sourcing agent each", order_id)
    await refresh_overlaps()
    await set_order_status(order_id, "sourcing")
    return True


STUCK_AFTER = timedelta(minutes=6)  # a search still "running" after this was killed by the host


async def source_material(order_id: str, material_id: str) -> dict:
    """Run one material agent. Safe to call twice: a finished or running search
    is not repeated. A failed search does not fail the order; the buyer can add
    suppliers by hand on the approval screen."""
    m = await store.get("materials", material_id)
    if not m or m["order_id"] != order_id:
        raise ValueError(f"Material {material_id} is not part of this order")
    status = m.get("sourcing_status") or "pending"
    started = m.get("sourcing_started_at")
    running_ok = (status == "running" and started
                  and datetime.now(timezone.utc) - datetime.fromisoformat(started) < STUCK_AFTER)
    if status in ("done", "failed") or running_ok:
        return m

    await store.update("materials", material_id, {"sourcing_status": "running",
                                                  "sourcing_started_at": now_iso()})
    order = await store.get("orders", order_id)
    try:
        await find_material_suppliers(order, m)
        await store.update("materials", material_id, {"sourcing_status": "done"})
    except Exception as e:  # noqa: BLE001
        print(f"source_material {material_id} failed: {e!r}")
        await log(f"Material agent ({m['name']})", "agent",
                  f"Search failed ({_err(e)}). Add suppliers by hand before approving.", order_id)
        await store.update("materials", material_id, {"sourcing_status": "failed"})

    mats = await store.list("materials", order_id=order_id)
    order = await store.get("orders", order_id)
    if order["status"] == "sourcing" and all(x.get("sourcing_status") in ("done", "failed") for x in mats):
        await set_order_status(order_id, "awaiting_approval")
    return await store.get("materials", material_id)


async def find_material_suppliers(order: dict, material: dict) -> list[dict]:
    """One material agent. Known suppliers from our order history come first,
    then Grok searches the web for new ones. Saves the list on the material
    for the buyer to review; does NOT call anyone."""
    agent = f"Material agent ({material['name']})"
    n = settings.suppliers_per_material

    history = await supplier_history(material["canonical_name"])
    known = [{"name": h["supplier"], "phone": h["phone"], "location": "",
              "source_url": None, "previous_orders": h["orders"]}
             for h in sorted(history.values(), key=lambda h: -h["orders"])][:n]
    if known:
        await log(agent, "agent",
                  f"History: ordered {material['canonical_name']} before from "
                  + ", ".join(f"{k['name']} ({k['previous_orders']}x)" for k in known), order["id"])

    new = await grok.find_suppliers(material, order["location"], known, max(1, n - len(known)))
    await log(agent, "agent", f"Found {len(new)} new suppliers", order["id"])
    suppliers = known + [{**s, "previous_orders": 0} for s in new]
    missing = sum(1 for s in suppliers if not s.get("phone"))
    if missing:
        await log(agent, "agent", f"{missing} suppliers have no phone number", order["id"])
    await store.update("materials", material["id"], {"suppliers": suppliers})
    return suppliers


# ------------------------------------------------------------ 3. human approval

async def update_plan(order_id: str, edits: list[dict], actor: str) -> None:
    """Buyer edits before approval: spec and the supplier list (its order is the call order)."""
    order = await store.get("orders", order_id)
    if order["status"] != "awaiting_approval":
        raise PermissionError(f"Order is {order['status']}, not awaiting_approval")
    for e in edits:
        m = await store.get("materials", e["material_id"])
        if not m or m["order_id"] != order_id:
            raise ValueError(f"Material {e['material_id']} is not part of this order")
        fields = {}
        if e.get("spec") is not None and e["spec"] != m.get("spec"):
            fields["spec"] = e["spec"]
        if e.get("suppliers") is not None:
            fields["suppliers"] = [{"previous_orders": 0, "location": "", "source_url": None, **s}
                                   for s in e["suppliers"]]
        if fields:
            await store.update("materials", m["id"], fields)
            await log(actor, "human", f"Edited {', '.join(fields)} for {m['name']}", order_id)


async def approve(order_id: str, actor: str) -> None:
    """The only way calls start. Creates call jobs from the approved lists, in order."""
    order = await store.get("orders", order_id)
    if order["status"] != "awaiting_approval":
        raise PermissionError(f"Order is {order['status']}, not awaiting_approval")
    await store.update("orders", order_id, {"approved_by": actor, "approved_at": now_iso()})
    await log(actor, "human", "Approved specs and supplier lists, calls can start", order_id)
    await set_order_status(order_id, "calling")

    materials = await store.list("materials", order_id=order_id)
    job_lists = [await prepare_calls(order, m) for m in materials]
    jobs = [j for jl in job_lists for j in jl]  # all jobs exist before any call starts
    if not jobs:
        await compare(order_id)
        return
    slots = asyncio.Semaphore(settings.mazed_max_concurrent_calls)
    await asyncio.gather(*(dispatch_call(j, slots) for j in jobs))


# ------------------------------------------------------------ 4. calls

async def prepare_calls(order: dict, material: dict) -> list[dict]:
    """Call jobs for the approved suppliers, in the approved order."""
    agent = f"Material agent ({material['name']})"
    suppliers = [s for s in (material.get("suppliers") or []) if s.get("phone")]
    to_call = suppliers[:settings.max_calls_per_material]
    if len(to_call) < len(suppliers):
        await log(agent, "agent", f"Listed {len(suppliers)} suppliers, calling the first {len(to_call)}",
                  order["id"])

    jobs = []
    for i, s in enumerate(to_call):
        # Safety: in real-call mode a teammate's phone stands in for each supplier.
        if not settings.mock_mazed and settings.allowed_call_numbers:
            s = {**s, "phone": settings.allowed_call_numbers[i % len(settings.allowed_call_numbers)]}

        reused = await find_fresh_quote(material["canonical_name"], s["name"])
        if reused:
            await store.insert("quotes", {**reused, "id": new_id("q"), "order_id": order["id"],
                                          "material_id": material["id"], "reused": True})
            await log(agent, "agent", f"Reused quote from {s['name']}", order["id"])
            continue

        job = {"id": new_id("call"), "order_id": order["id"], "material_id": material["id"],
               "supplier": s, "material_name": material["name"], "spec": material.get("spec"),
               "qty": material["qty"],
               "unit": material["unit"], "needed_by": material["needed_by"],
               "status": "pending", "created_at": now_iso()}
        jobs.append(await store.insert("call_jobs", job))
    return jobs


async def supplier_history(canonical: str) -> dict[str, dict]:
    """Our past purchase orders for this material, grouped by supplier:
    {supplier: {supplier, phone, orders, last_unit_price_eur, last_order_id}}."""
    out: dict[str, dict] = {}
    for po in await store.list("purchase_orders", material_canonical=canonical):
        q = await store.get("quotes", po["quote_id"]) or {}
        h = out.setdefault(po["supplier"], {"supplier": po["supplier"], "phone": q.get("phone", ""),
                                            "orders": 0, "last_unit_price_eur": None,
                                            "last_order_id": None})
        h["orders"] += 1
        h["last_unit_price_eur"] = q.get("unit_price_eur")
        h["last_order_id"] = po["order_id"]
    return out


async def find_fresh_quote(canonical: str, supplier: str) -> dict | None:
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.quote_reuse_days)
    for q in await store.list("quotes", material_canonical=canonical, supplier=supplier):
        if (q.get("can_supply") is not False and q.get("unit_price_eur") is not None
                and datetime.fromisoformat(q["quoted_at"]) >= cutoff):
            return q
    return None


async def dispatch_call(job: dict, slots: asyncio.Semaphore) -> None:
    order = await store.get("orders", job["order_id"])
    if not order.get("approved_by"):  # hard rule: no call without human approval
        raise PermissionError("Order not approved, refusing to call")
    await log("Mazed", "agent", f"Calling {job['supplier']['name']} about {job['material_name']}",
              job["order_id"])
    try:
        async with slots:  # limit simultaneous calls to Mazed
            result = await mazed.start_call(job)
    except Exception as e:  # noqa: BLE001 - any failure marks the call failed
        result = {"call_id": job["id"], "status": "failed", "summary": str(e)}
    if result is not None:  # mock mode or immediate failure
        await handle_call_result(result)


# ------------------------------------------------------------ 3. call results

async def handle_call_result(result: dict) -> None:
    """Shared by the mock and POST /webhooks/mazed."""
    job = await store.get("call_jobs", result["call_id"])
    if job is None or job["status"] != "pending":
        return  # unknown or duplicate webhook
    await store.update("call_jobs", job["id"], {"status": result["status"]})

    if result["status"] == "completed":
        material = await store.get("materials", job["material_id"])
        unit = result.get("unit_price_eur")
        total = result.get("total_price_eur")
        if unit is None and total is not None and material["qty"]:
            unit = round(total / float(material["qty"]), 4)
        if total is None and unit is not None:
            total = round(unit * float(material["qty"]), 2)
        can_supply = result.get("can_supply")
        await store.insert("quotes", {
            "id": new_id("q"), "order_id": job["order_id"], "material_id": job["material_id"],
            "material_canonical": material["canonical_name"],
            "supplier": job["supplier"]["name"], "phone": job["supplier"]["phone"],
            "can_supply": can_supply if can_supply is not None else True,
            "unit_price_eur": unit, "total_price_eur": total,
            **{k: result.get(k) for k in ["delivery_date", "lead_time_days", "payment_terms",
                                          "min_order_qty", "quote_valid_until", "alternative_spec",
                                          "notes", "summary"]},
            "quoted_at": now_iso(), "reused": False,
        })
        if can_supply is False:
            await log("Mazed", "agent", f"{job['supplier']['name']} cannot supply {job['material_name']} to spec",
                      job["order_id"])
        else:
            await log("Mazed", "agent",
                      f"{job['supplier']['name']}: EUR {total} total, {result.get('lead_time_days')} days, "
                      f"{result.get('payment_terms')}", job["order_id"])
    else:
        await log("Mazed", "agent", f"{job['supplier']['name']}: {result['status']}", job["order_id"])

    pending = [j for j in await store.list("call_jobs", order_id=job["order_id"])
               if j["status"] == "pending"]
    order = await store.get("orders", job["order_id"])
    if not pending and order["status"] == "calling":
        await compare(job["order_id"])


# ------------------------------------------------------------ 4. compare

async def compare(order_id: str) -> None:
    await set_order_status(order_id, "comparing")
    notes = await store.list("notes")
    for m in await store.list("materials", order_id=order_id):
        quotes = await store.list("quotes", material_id=m["id"])
        relevant = [n for n in notes if n.get("material_canonical") in (None, m["canonical_name"])]
        history = await supplier_history(m["canonical_name"])
        ranking = await grok.rank_quotes(m, quotes, relevant, history) if quotes else []
        top = next((r["quote_id"] for r in sorted(ranking, key=lambda r: r["rank"])), None)
        await store.update("materials", m["id"], {"ranking": ranking, "recommended_quote_id": top})
    await log("Master agent", "agent", "Comparison ready", order_id)
    await set_order_status(order_id, "awaiting_pick")


# ------------------------------------------------------------ 5. pick and order

async def place_orders(order_id: str, selections: list[dict], buyer: str) -> list[dict]:
    pos = []
    for sel in selections:
        q = await store.get("quotes", sel["quote_id"])
        m = await store.get("materials", sel["material_id"])
        if not q or not m or q["material_id"] != m["id"]:
            raise ValueError(f"Quote {sel['quote_id']} does not belong to material {sel['material_id']}")
        if q.get("can_supply") is False or q.get("unit_price_eur") is None:
            raise ValueError(f"{q['supplier']} has no valid quote for {m['name']}")
        await log(buyer, "human", f"Picked {q['supplier']} for {m['name']}", order_id)
        po = {"id": new_id("po"), "order_id": order_id, "material_id": m["id"], "quote_id": q["id"],
              "material_canonical": m["canonical_name"], "supplier": q["supplier"], "amount_eur": round((q["unit_price_eur"] or 0) * m["qty"], 2),
              "status": "ordered"}
        chain = await avalanche.create_order(po)
        po.update(chain)
        pos.append(await store.insert("purchase_orders", po))
        await log("Order agent", "agent",
                  f"Purchase order to {q['supplier']}, EUR {po['amount_eur']} locked in escrow", order_id)
    await set_order_status(order_id, "ordered")
    return pos


async def advance_status(order_id: str, status: str, actor: str) -> None:
    if status not in ("shipped", "delivered"):
        raise ValueError("Only shipped or delivered can be set by hand")
    for po in await store.list("purchase_orders", order_id=order_id):
        tx = await avalanche.update_status(po.get("chain_order_id") or 0, status)
        await store.update("purchase_orders", po["id"], {"status": status, "status_tx_hash": tx})
    await log(actor, "human", f"Marked {status}", order_id)
    await set_order_status(order_id, status)
    if status == "delivered":
        await log("Order agent", "agent", "Delivery confirmed, escrow released to suppliers", order_id)
        await set_order_status(order_id, "paid")


# ------------------------------------------------------------ team view

OPEN = {"new", "planning", "sourcing", "awaiting_approval", "calling", "comparing", "awaiting_pick"}


async def refresh_overlaps() -> list[dict]:
    """Group open orders by canonical material. Two or more orders = an overlap."""
    orders = {o["id"]: o for o in await store.list("orders") if o["status"] in OPEN}
    groups: dict[str, list[dict]] = {}
    for m in await store.list("materials"):
        if m["order_id"] in orders:
            groups.setdefault(m["canonical_name"], []).append(m)

    existing = {o["canonical_name"]: o for o in await store.list("overlap_alerts")}
    result = []
    for name, mats in groups.items():
        order_ids = sorted({m["order_id"] for m in mats})
        if len(order_ids) < 2:
            continue
        row = {"canonical_name": name, "order_ids": order_ids,
               "buyer_ids": sorted({orders[i]["buyer_id"] for i in order_ids}),
               "total_qty": round(sum(m["qty"] for m in mats), 2), "unit": mats[0]["unit"]}
        if name in existing:
            row = await store.update("overlap_alerts", existing[name]["id"], row)
        else:
            row = await store.insert("overlap_alerts", {"id": new_id("ovl"), "combined": False, **row})
            await log("Overlap check", "agent",
                      f"{len(order_ids)} orders need {name} ({row['total_qty']} {row['unit']})")
        result.append(row)
    return result


async def combine_overlap(overlap_id: str, actor: str) -> dict:
    """TODO(grok-stream): ask the best supplier for one quote on the total quantity.
    For now this marks the overlap as combined and logs it."""
    ovl = await store.update("overlap_alerts", overlap_id, {"combined": True})
    await log(actor, "human",
              f"Combined {ovl['canonical_name']} across {len(ovl['order_ids'])} orders "
              f"({ovl['total_qty']} {ovl['unit']})")
    return ovl
