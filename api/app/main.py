"""HTTP API. Endpoint list and who calls what: docs/SYSTEM_DESIGN.md, "Backend API".

Run locally:  cd api && uvicorn app.main:app --reload
Docs:         http://localhost:8000/docs
"""

from __future__ import annotations

import secrets
from decimal import InvalidOperation

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from .agents import pipeline
from . import directory
from .config import settings
from .integrations import avalanche, mazed
from .models import ClubRequest, NoteCreate, OrderCreate, PlanEdit, SelectionRequest, StatusUpdate
from .store import log, now_iso, store

app = FastAPI(title="Order Agent API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=[settings.web_origin], allow_methods=["*"],
                   allow_headers=["*"])


@app.get("/health")
async def health():
    return {"ok": True, "mock": {"grok": settings.mock_grok, "mazed": settings.mock_mazed,
                                 "chain": settings.mock_chain},
            "store": type(store).__name__}


async def identity(request: Request):
    header = request.headers.get("authorization", "")
    for entry in settings.buyer_tokens.split(","):
        buyer, _, token = entry.strip().partition(":")
        if buyer and len(token) >= 32 and secrets.compare_digest(header.encode(), f"Bearer {token}".encode()):
            return buyer
    raise HTTPException(401, "A configured buyer token is required")


async def owner(order_id: str, buyer: str = Depends(identity)):
    order = await store.get("orders", order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    if order["buyer_id"] != buyer:
        raise HTTPException(403, "Only the assigned buyer may change this order")
    return order


team = APIRouter(dependencies=[Depends(identity)])


@team.get("/me")
async def me(buyer: str = Depends(identity)):
    return {"buyer_id": buyer}


# ------------------------------------------------------------ orders

@team.post("/orders")
async def create_order(body: OrderCreate, buyer: str = Depends(identity)):
    if body.buyer_id != buyer:
        raise HTTPException(403, "Create orders under your own buyer ID")
    order = {"id": pipeline.new_id("ord"), **body.model_dump(mode="json"),
             "status": "new", "created_at": now_iso()}
    await store.insert("orders", order)
    await log(body.buyer_id, "human", f"Created order: {body.customer}, {body.product}", order["id"])
    # Master agent only (status ends at `sourcing`). Then run the material
    # agents: POST /orders/{id}/materials/{mid}/source each (dashboard, one
    # request per material) or POST /orders/{id}/source (all at once). Nothing is
    # called until a buyer approves via POST /orders/{id}/approve.
    await pipeline.plan_order(order["id"])
    return await get_order(order["id"])


@team.post("/orders/{order_id}/source")
async def source_all(order_id: str, assigned: dict = Depends(owner)):
    """Run every pending material agent in this one request (tests, scripts)."""
    if not await store.get("orders", order_id):
        raise HTTPException(404, "Order not found")
    for m in await store.list("materials", order_id=order_id):
        await pipeline.source_material(order_id, m["id"])
    return await get_order(order_id)


@team.post("/orders/{order_id}/materials/{material_id}/source")
async def source_one(order_id: str, material_id: str, assigned: dict = Depends(owner)):
    """Run one material agent (the dashboard calls this once per material, in parallel)."""
    try:
        return await pipeline.source_material(order_id, material_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@team.get("/orders/{order_id}/plan")
async def get_plan(order_id: str):
    """What the buyer reviews before approving: spec, brief and suppliers per material."""
    order = await store.get("orders", order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    return {"order_id": order_id, "status": order["status"],
            "materials": [{k: m.get(k) for k in ("id", "name", "canonical_name", "qty", "unit",
                                                  "needed_by", "spec", "search_brief", "suppliers")}
                          for m in await store.list("materials", order_id=order_id)]}


@team.put("/orders/{order_id}/plan")
async def edit_plan(order_id: str, body: PlanEdit, assigned: dict = Depends(owner)):
    if not await store.get("orders", order_id):
        raise HTTPException(404, "Order not found")
    try:
        await pipeline.update_plan(order_id, [m.model_dump() for m in body.materials], assigned["buyer_id"])
    except PermissionError as e:
        raise HTTPException(409, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return await get_plan(order_id)


@team.post("/orders/{order_id}/approve")
async def approve(order_id: str, order: dict = Depends(owner)):
    try:
        await pipeline.approve(order, order["buyer_id"])
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return await get_order(order_id)


@team.post("/calls/tick")
async def tick():
    await pipeline.service_calls()
    return {"ok": True}


@team.get("/orders")
async def list_orders():
    return sorted(await store.list("orders"), key=lambda o: o["created_at"], reverse=True)


@team.get("/orders/{order_id}")
async def get_order(order_id: str):
    order = await store.get("orders", order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    pos = await store.list("purchase_orders", order_id=order_id)
    for po in pos:
        # Mock hashes are fake, so only real chain transactions get an explorer link.
        if po.get("tx_hash") and not settings.mock_chain:
            po["explorer_url"] = avalanche.explorer_url(po["tx_hash"])
    return {**order, "materials": await store.list("materials", order_id=order_id),
            "purchase_orders": pos,
            "calls": await store.list("call_jobs", order_id=order_id)}


@team.get("/orders/{order_id}/comparison")
async def get_comparison(order_id: str):
    if not await store.get("orders", order_id):
        raise HTTPException(404, "Order not found")
    out = []
    for m in await store.list("materials", order_id=order_id):
        out.append({"material_id": m["id"], "material_name": m["name"], "qty": m["qty"],
                    "unit": m["unit"], "quotes": [
                        {**q, "eligible": pipeline.eligible(q)}
                        for q in await store.list("quotes", material_id=m["id"])],
                    "ranking": m.get("ranking") or [],
                    "recommended_quote_id": m.get("recommended_quote_id")})
    return {"order_id": order_id, "materials": out}


@team.post("/orders/{order_id}/selections")
async def select(order_id: str, body: SelectionRequest, assigned: dict = Depends(owner)):
    order = await store.get("orders", order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    if order["status"] != "awaiting_pick":
        raise HTTPException(409, f"Order is {order['status']}, not awaiting_pick")
    try:
        return await pipeline.place_orders(order_id, [s.model_dump() for s in body.selections],
                                           assigned["buyer_id"])
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@team.post("/orders/{order_id}/status")
async def set_status(order_id: str, body: StatusUpdate, order: dict = Depends(owner)):
    try:
        await pipeline.advance_status(order_id, body.purchase_order_id, body.status.value, order["buyer_id"])
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return await get_order(order_id)


# ------------------------------------------------------------ Mazed webhook

@app.post("/webhooks/mazed")
async def mazed_webhook(request: Request):
    secret = settings.mazed_webhook_secret
    if not secret or not secrets.compare_digest(
            request.headers.get("x-webhook-secret", "").encode(), secret.encode()):
        raise HTTPException(401, "Bad webhook secret")
    try:
        result = mazed.parse_webhook(await request.json())
        job = await store.get("call_jobs", result["call_id"])
        if not job:
            raise HTTPException(404, "Unknown call")
        await pipeline.handle_call_result(result)
    except (ValueError, TypeError, AttributeError, InvalidOperation) as exc:
        raise HTTPException(422, "Invalid call result or ambiguous quotation") from exc
    await pipeline.service_calls(job["order_id"])
    return {"ok": True}


# ------------------------------------------------------------ team view

@team.get("/suppliers")
async def suppliers():
    contacts = await store.list("suppliers", origin=directory.origin())
    links = await store.list("supplier_materials")
    by_id = {}
    for link in links:
        by_id.setdefault(link["supplier_id"], set()).add(link["material"])
    return [{**c, "materials": sorted(by_id.get(c["id"], []))} for c in contacts]


@team.get("/team/board")
async def team_board():
    orders = await store.list("orders")
    return [{**b, "orders": [o for o in orders if o["buyer_id"] == b["id"]]}
            for b in await store.list("buyers")]


@team.get("/overlaps")
async def overlaps():
    return await pipeline.refresh_overlaps()


@team.post("/overlaps/{overlap_id}/combine")
async def combine(overlap_id: str, actor: str = Depends(identity)):
    if not await store.get("overlap_alerts", overlap_id):
        raise HTTPException(404, "Overlap not found")
    return await pipeline.combine_overlap(overlap_id, actor)


@team.get("/shipping")
async def shipping():
    """Who orders what from where, plus lines that can share one parcel."""
    return await pipeline.shipping_map()


@team.post("/shipments")
async def club(body: ClubRequest, actor: str = Depends(identity)):
    try:
        return await pipeline.club_shipment(body.material_ids, actor)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@team.get("/notes")
async def list_notes():
    return await store.list("notes")


@team.post("/notes")
async def add_note(body: NoteCreate, buyer: str = Depends(identity)):
    body.author = buyer
    note = {"id": pipeline.new_id("note"), **body.model_dump(), "created_at": now_iso()}
    if note.get("material_canonical"):
        note["material_canonical"] = note["material_canonical"].strip().lower()
    await store.insert("notes", note)
    await log(body.author, "human", f"Added note{' on ' + body.supplier if body.supplier else ''}")
    return note


@team.get("/activity")
async def activity(limit: int = 50):
    rows = await store.list("activity")
    return sorted(rows, key=lambda r: r["created_at"], reverse=True)[:limit]


app.include_router(team)
