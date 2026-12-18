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
import math
from datetime import datetime, timedelta, timezone

from ..config import settings
from .. import directory
from ..integrations import avalanche, grok, mazed
from ..store import log, now_iso, store


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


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
    known = await directory.cached(material, order["location"])
    for contact in known:
        contact["previous_orders"] = history.get(contact["name"], {}).get("orders", 0)
    known.sort(key=lambda c: -c["previous_orders"])
    known = known[:n]
    if history and known:
        await log(agent, "agent",
                  f"History: ordered {material['canonical_name']} before from "
                  + ", ".join(f"{k['name']} ({k['previous_orders']}x)" for k in known), order["id"])

    raw = await grok.find_suppliers(material, order["location"], known, n - len(known)) if len(known) < n else []
    new = await directory.save(raw, material, order["location"])
    for contact in new:
        contact["previous_orders"] = history.get(contact["name"], {}).get("orders", 0)
    await log(agent, "agent", f"Found {len(new)} new suppliers", order["id"])
    suppliers = known + new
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
            existing = {(s["name"], s["phone"]): s for s in m.get("suppliers") or []}
            fields["suppliers"] = [existing.get((s["name"], s["phone"])) or {
                "name": s["name"], "phone": s["phone"], "location": s.get("location", ""),
                "previous_orders": 0, "source_url": None, "verification_status": "manual"
            } for s in e["suppliers"]]
        if fields:
            await store.update("materials", m["id"], fields)
            await log(actor, "human", f"Edited {', '.join(fields)} for {m['name']}", order_id)


async def approve(order, actor):
    order_id = order["id"]
    materials = await store.list("materials", order_id=order_id)
    if not materials or any(not math.isfinite(m["qty"]) or m["qty"] <= 0
                            or not m["unit"].strip() or not m["name"].strip() for m in materials):
        raise ValueError("Invalid material plan")
    if settings.mazed_max_concurrent_calls < 1:
        raise ValueError("Call capacity must be positive")
    if not settings.mock_mazed and not (
        settings.mazed_webhook_secret and settings.allowed_call_numbers and settings.mazed_agent_id
        and settings.mazed_api_key and settings.mazed_base_url.startswith("https://")
        and settings.public_api_url.startswith("https://")
    ):
        raise ValueError("Configure Mazed, HTTPS, webhook secret and team phones first")
    if not await store.transition("orders", order_id, "awaiting_approval", status="sourcing",
                                  approved_by=actor, approved_at=now_iso()):
        raise ValueError("Plan is not awaiting approval")
    await log(actor, "human", "Approved material plan", order_id)
    await refresh_overlaps()
    for material in materials:
        await prepare_calls(order, material)
    await set_order_status(order_id, "calling")
    await service_calls(order_id)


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

        reused = await find_fresh_quote(material, order, s)
        if reused:
            await store.insert("quotes", {**reused, "id": new_id("q"), "order_id": order["id"],
                                          "material_id": material["id"], "reused": True})
            await log(agent, "agent", f"Reused quote from {s['name']}", order["id"])
            continue

        job = {"id": new_id("call"), "order_id": order["id"], "material_id": material["id"],
               "supplier": s, "material_name": material["name"], "spec": material.get("spec"),
               "qty": material["qty"],
               "unit": material["unit"], "needed_by": material["needed_by"],
               "status": "queued", "created_at": now_iso()}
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


def eligible(q):
    return (q.get("mock_source") is settings.mock_mazed
            and q.get("can_supply") is True and (q.get("unit_price_eur") or 0) > 0
            and (q.get("total_price_eur") or 0) > 0
            and (not q.get("quote_valid_until") or q["quote_valid_until"] >= now_iso()[:10]))


async def find_fresh_quote(material, order, supplier):
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.quote_reuse_days)
    rows = await store.list("quotes", material_canonical=material["canonical_name"],
                            supplier=supplier["name"])
    for q in sorted(rows, key=lambda row: row["quoted_at"], reverse=True):
        if (q["reused"] or not eligible(q) or not q.get("quote_valid_until")
                or q["phone"] != supplier["phone"] or datetime.fromisoformat(q["quoted_at"]) < cutoff):
            continue
        original = await store.get("materials", q["material_id"])
        previous = await store.get("orders", q["order_id"])
        if (original and previous and previous["location"] == order["location"]
                and all(original.get(k) == material.get(k)
                        for k in ("name", "spec", "qty", "unit", "needed_by"))):
            return q
    return None


async def service_calls(order_id=None):
    """Run on approval, callbacks and scheduled ticks. Slots survive HTTP requests."""
    check = {order_id} if order_id else {
        o["id"] for o in await store.list("orders", status="calling")}
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=3)
    for job in await store.list("call_jobs", status="pending"):
        if datetime.fromisoformat(job["started_at"]) <= cutoff:
            await handle_call_result({"call_id": job["id"], "status": "no_answer"})
            check.add(job["order_id"])
    while job := await store.claim_call(settings.mazed_max_concurrent_calls):
        check.add(job["order_id"])
        await dispatch_call(job)
    for oid in check:
        jobs = await store.list("call_jobs", order_id=oid)
        if not any(j["status"] in ("queued", "pending") for j in jobs):
            if await store.transition("orders", oid, "calling", status="comparing"):
                try:
                    await compare(oid)
                except Exception:
                    await store.transition("orders", oid, "comparing", status="calling")
                    raise


async def dispatch_call(job):
    order = await store.get("orders", job["order_id"])
    if not order or order["status"] != "calling" or not order.get("approved_by"):
        raise PermissionError("Order not approved, refusing to call")
    await log("Mazed", "agent", f"Calling {job['supplier']['name']} about {job['material_name']}",
              job["order_id"])
    try:
        result = await mazed.start_call(job)
    except Exception:
        result = {"call_id": job["id"], "status": "failed"}
    if result is not None:
        await handle_call_result(result)


async def handle_call_result(result: dict) -> None:
    """Shared by the mock and POST /webhooks/mazed."""
    job = await store.get("call_jobs", result["call_id"])
    if job is None or job["status"] != "pending":
        return  # unknown or duplicate webhook
    quote = None

    if result["status"] == "completed":
        material = await store.get("materials", job["material_id"])
        unit, total = mazed.prices(result.get("unit_price_eur"), result.get("total_price_eur"),
                                   material["qty"])
        can_supply = result.get("can_supply") is True
        quote = {
            "id": new_id("q"), "order_id": job["order_id"], "material_id": job["material_id"],
            "material_canonical": material["canonical_name"],
            "supplier": job["supplier"]["name"], "phone": job["supplier"]["phone"],
            "can_supply": can_supply,
            "unit_price_eur": unit, "total_price_eur": total,
            **{k: result.get(k) for k in ["delivery_date", "lead_time_days", "payment_terms",
                                          "min_order_qty", "quote_valid_until", "alternative_spec",
                                          "notes", "summary"]},
            "quoted_at": now_iso(), "reused": False, "mock_source": settings.mock_mazed,
        }
    if await store.finish_call(job["id"], result["status"], quote):
        await log("Mazed", "agent", f"{job['supplier']['name']}: {result['status']}", job["order_id"])


async def compare(order_id: str) -> None:
    notes = await store.list("notes")
    for m in await store.list("materials", order_id=order_id):
        quotes = [q for q in await store.list("quotes", material_id=m["id"]) if eligible(q)]
        relevant = [n for n in notes if n.get("material_canonical") in (None, m["canonical_name"])]
        history = await supplier_history(m["canonical_name"])
        ranking = await grok.rank_quotes(m, quotes, relevant, history) if quotes else []
        ranking = [r for r in ranking if r["quote_id"] in {q["id"] for q in quotes}]
        top = next((r["quote_id"] for r in sorted(ranking, key=lambda r: r["rank"])), None)
        await store.update("materials", m["id"], {"ranking": ranking, "recommended_quote_id": top})
    await log("Master agent", "agent", "Comparison ready", order_id)
    await set_order_status(order_id, "awaiting_pick")


# ------------------------------------------------------------ 5. pick and order

async def place_orders(order_id: str, selections: list[dict], buyer: str) -> list[dict]:
    materials = {m["id"]: m for m in await store.list("materials", order_id=order_id)}
    if (not materials or len(selections) != len(materials)
            or {s["material_id"] for s in selections} != set(materials)):
        raise ValueError("Select exactly one quote per material on this order")
    pos = []
    for sel in selections:
        m = materials[sel["material_id"]]
        q = await store.get("quotes", sel["quote_id"])
        if not q or q["order_id"] != order_id or q["material_id"] != m["id"] or not eligible(q):
            raise ValueError("Invalid or expired quotation")
        pos.append({"id": new_id("po"), "order_id": order_id, "material_id": m["id"],
                    "quote_id": q["id"], "material_canonical": m["canonical_name"],
                    "supplier": q["supplier"], "amount_eur": q["total_price_eur"], "status": "ordered"})
    if not settings.mock_chain:
        raise ValueError("Live settlement is disabled")
    for po in pos:
        po.update(await avalanche.create_order(po))
    if not await store.place(order_id, pos):
        raise ValueError("Order already processed")
    await log(buyer, "human", f"Created {len(pos)} simulated purchase orders", order_id)
    return pos


async def advance_status(order_id, po_id, status, actor):
    expected = {"shipped": "ordered", "delivered": "shipped"}.get(status)
    po = await store.get("purchase_orders", po_id)
    order = await store.get("orders", order_id)
    if (not settings.mock_chain or not expected or not po or po["order_id"] != order_id
            or order["status"] not in ("ordered", "shipped") or po["status"] != expected
            or po.get("chain_order_id") is None):
        raise ValueError("Invalid purchase order transition")
    tx = await avalanche.update_status(po["chain_order_id"], status)
    if not await store.ship_or_receive(order_id, po_id, expected, status, tx):
        raise ValueError("Purchase order changed")
    await log(actor, "human", f"{po_id} marked {status} (simulation)", order_id)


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


# ------------------------------------------------------------ club orders into one parcel

ACTIVE = OPEN | {"ordered", "shipped"}


def _key(name: str) -> str:
    return " ".join((name or "").lower().split())


async def shipping_map() -> dict:
    """Who orders what from where, and which lines can share one order and one parcel.

    Supplier per material line: the placed purchase order if there is one ("ordered"),
    else the best quote that can supply ("quoted"), else the material agent's first
    supplier ("candidate"). Lines group by supplier; 2+ orders at one supplier = one parcel.
    """
    orders = {o["id"]: o for o in await store.list("orders") if o["status"] in ACTIVE}
    pos = {p["material_id"]: p for p in await store.list("purchase_orders")}
    quotes: dict[str, list[dict]] = {}
    for q in await store.list("quotes"):
        quotes.setdefault(q["material_id"], []).append(q)
    shipped = {}
    shipments = await store.list("shipments")
    for sh in shipments:
        for mid in sh["material_ids"]:
            shipped[mid] = sh["id"]

    lines = []
    for m in await store.list("materials"):
        o = orders.get(m["order_id"])
        if not o:
            continue
        listed = m.get("suppliers") or []
        where = {_key(s["name"]): s.get("location", "") for s in listed}
        po = pos.get(m["id"])
        good = sorted((q for q in quotes.get(m["id"], []) if q.get("can_supply")),
                      key=lambda q: (q.get("total_price_eur") is None, q.get("total_price_eur") or 0))
        if po:
            supplier, stage = po["supplier"], "ordered"
        elif good:
            supplier, stage = good[0]["supplier"], "quoted"
        elif listed:
            supplier, stage = listed[0]["name"], "candidate"
        else:
            supplier, stage = None, "searching"
        lines.append({
            "material_id": m["id"], "order_id": o["id"], "customer": o["customer"],
            "buyer_id": o["buyer_id"], "order_status": o["status"],
            "material": m["name"], "canonical_name": m["canonical_name"],
            "qty": m["qty"], "unit": m["unit"], "needed_by": str(m["needed_by"]),
            "supplier": supplier, "supplier_location": where.get(_key(supplier or ""), ""),
            "stage": stage, "candidates": [s["name"] for s in listed],
            "shipment_id": shipped.get(m["id"]),
        })

    groups: dict[str, list[dict]] = {}
    for ln in lines:
        if ln["supplier"] and not ln["shipment_id"]:
            groups.setdefault(_key(ln["supplier"]), []).append(ln)
    clubs = []
    for items in groups.values():
        if len({i["order_id"] for i in items}) < 2:
            continue
        same = {}
        for i in items:
            same.setdefault(i["canonical_name"], set()).add(i["order_id"])
        clubs.append({
            "supplier": items[0]["supplier"], "supplier_location": items[0]["supplier_location"],
            "material_ids": [i["material_id"] for i in items],
            "order_ids": sorted({i["order_id"] for i in items}),
            "buyer_ids": sorted({i["buyer_id"] for i in items}),
            "ship_by": min(i["needed_by"] for i in items),
            "same_product": sorted(k for k, v in same.items() if len(v) > 1),
            "lines": items,
        })

    # Same product in 2+ orders but no common supplier yet: suggest one both lists contain.
    by_product: dict[str, list[dict]] = {}
    for ln in lines:
        if not ln["shipment_id"]:
            by_product.setdefault(ln["canonical_name"], []).append(ln)
    product_matches = []
    for name, items in by_product.items():
        if len({i["order_id"] for i in items}) < 2:
            continue
        if len({_key(i["supplier"] or "") for i in items}) == 1 and items[0]["supplier"]:
            continue  # already in a supplier club above
        common = set.intersection(*({_key(c) for c in i["candidates"]} for i in items))
        names = {_key(c): c for i in items for c in i["candidates"]}
        product_matches.append({
            "canonical_name": name, "total_qty": round(sum(i["qty"] for i in items), 2),
            "unit": items[0]["unit"], "order_ids": sorted({i["order_id"] for i in items}),
            "buyer_ids": sorted({i["buyer_id"] for i in items}),
            "common_suppliers": sorted(names[k] for k in common), "lines": items,
        })

    return {"lines": sorted(lines, key=lambda l: (l["supplier"] or "~", l["needed_by"])),
            "clubs": sorted(clubs, key=lambda c: c["ship_by"]),
            "product_matches": product_matches,
            "shipments": sorted(shipments, key=lambda s: str(s.get("created_at") or ""), reverse=True)}


async def club_shipment(material_ids: list[str], actor: str) -> dict:
    """Put material lines from several orders into one order and one parcel at one supplier."""
    view = await shipping_map()
    lines = {l["material_id"]: l for l in view["lines"]}
    picked = [lines.get(mid) for mid in dict.fromkeys(material_ids)]
    if len(picked) < 2 or any(l is None for l in picked):
        raise ValueError("Pick at least two open material lines")
    if any(l["shipment_id"] for l in picked):
        raise ValueError("A line is already in a shipment")
    if len({_key(l["supplier"] or "") for l in picked}) != 1 or not picked[0]["supplier"]:
        raise ValueError("All lines must come from the same supplier")
    if len({l["order_id"] for l in picked}) < 2:
        raise ValueError("Lines must come from at least two orders")
    row = await store.insert("shipments", {
        "id": new_id("shp"), "supplier": picked[0]["supplier"],
        "supplier_location": picked[0]["supplier_location"],
        "material_ids": [l["material_id"] for l in picked],
        "order_ids": sorted({l["order_id"] for l in picked}),
        "buyer_ids": sorted({l["buyer_id"] for l in picked}),
        "ship_by": min(l["needed_by"] for l in picked),
        "status": "planned", "created_by": actor, "created_at": now_iso(),
    })
    await log(actor, "human",
              f"Clubbed {len(picked)} lines from {len(row['order_ids'])} orders "
              f"({', '.join(row['buyer_ids'])}) into one parcel from {row['supplier']}, ship by {row['ship_by']}")
    return row
