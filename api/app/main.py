"""HTTP API. Endpoint list and who calls what: docs/SYSTEM_DESIGN.md, "Backend API".

Run locally:  cd api && uvicorn app.main:app --reload
Docs:         http://localhost:8000/docs
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from .agents import pipeline
from .config import settings
from .integrations import avalanche, mazed
from .models import NoteCreate, OrderCreate, PlanEdit, SelectionRequest, StatusUpdate
from .store import log, now_iso, store

app = FastAPI(title="Order Agent API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=[settings.web_origin], allow_methods=["*"],
                   allow_headers=["*"])


@app.get("/health")
async def health():
    return {"ok": True, "mock": {"grok": settings.mock_grok, "mazed": settings.mock_mazed,
                                 "chain": settings.mock_chain},
            "store": type(store).__name__}


# ------------------------------------------------------------ orders

@app.post("/orders")
async def create_order(body: OrderCreate):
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


@app.post("/orders/{order_id}/source")
async def source_all(order_id: str):
    """Run every pending material agent in this one request (tests, scripts)."""
    if not await store.get("orders", order_id):
        raise HTTPException(404, "Order not found")
    for m in await store.list("materials", order_id=order_id):
        await pipeline.source_material(order_id, m["id"])
    return await get_order(order_id)


@app.post("/orders/{order_id}/materials/{material_id}/source")
async def source_one(order_id: str, material_id: str):
    """Run one material agent (the dashboard calls this once per material, in parallel)."""
    try:
        return await pipeline.source_material(order_id, material_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@app.get("/orders")
async def list_orders():
    return sorted(await store.list("orders"), key=lambda o: o["created_at"], reverse=True)


@app.get("/orders/{order_id}")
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


@app.get("/orders/{order_id}/plan")
async def get_plan(order_id: str):
    """What the buyer reviews before approving: spec, brief and suppliers per material."""
    order = await store.get("orders", order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    return {"order_id": order_id, "status": order["status"],
            "materials": [{k: m.get(k) for k in ("id", "name", "canonical_name", "qty", "unit",
                                                  "needed_by", "spec", "search_brief", "suppliers")}
                          for m in await store.list("materials", order_id=order_id)]}


@app.put("/orders/{order_id}/plan")
async def edit_plan(order_id: str, body: PlanEdit, buyer: str = "buyer"):
    if not await store.get("orders", order_id):
        raise HTTPException(404, "Order not found")
    try:
        await pipeline.update_plan(order_id, [m.model_dump() for m in body.materials], buyer)
    except PermissionError as e:
        raise HTTPException(409, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return await get_plan(order_id)


@app.post("/orders/{order_id}/approve")
async def approve(order_id: str, buyer: str = "buyer"):
    """Human approval gate: the only way supplier calls start."""
    if not await store.get("orders", order_id):
        raise HTTPException(404, "Order not found")
    try:
        await pipeline.approve(order_id, buyer)
    except PermissionError as e:
        raise HTTPException(409, str(e)) from e
    return await get_order(order_id)


@app.get("/orders/{order_id}/comparison")
async def get_comparison(order_id: str):
    if not await store.get("orders", order_id):
        raise HTTPException(404, "Order not found")
    out = []
    for m in await store.list("materials", order_id=order_id):
        out.append({"material_id": m["id"], "material_name": m["name"], "qty": m["qty"],
                    "unit": m["unit"], "quotes": await store.list("quotes", material_id=m["id"]),
                    "ranking": m.get("ranking") or [],
                    "recommended_quote_id": m.get("recommended_quote_id")})
    return {"order_id": order_id, "materials": out}


@app.post("/orders/{order_id}/selections")
async def select(order_id: str, body: SelectionRequest, buyer: str = "buyer"):
    order = await store.get("orders", order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    if order["status"] != "awaiting_pick":
        raise HTTPException(409, f"Order is {order['status']}, not awaiting_pick")
    try:
        return await pipeline.place_orders(order_id, [s.model_dump() for s in body.selections],
                                           buyer)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/orders/{order_id}/status")
async def set_status(order_id: str, body: StatusUpdate, actor: str = "supplier"):
    try:
        await pipeline.advance_status(order_id, body.status.value, actor)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return await get_order(order_id)


# ------------------------------------------------------------ Mazed webhook

@app.post("/webhooks/mazed")
async def mazed_webhook(request: Request):
    if settings.mazed_webhook_secret:
        # TODO(mazed-stream): switch to Mazed's real signature check if they sign payloads.
        if request.headers.get("x-webhook-secret") != settings.mazed_webhook_secret:
            raise HTTPException(401, "Bad webhook secret")
    result = mazed.parse_webhook(await request.json())
    if not result.get("call_id"):
        raise HTTPException(400, "No call_id in payload")
    await pipeline.handle_call_result(result)
    return {"ok": True}


# ------------------------------------------------------------ team view

@app.get("/team/board")
async def team_board():
    orders = await store.list("orders")
    return [{**b, "orders": [o for o in orders if o["buyer_id"] == b["id"]]}
            for b in await store.list("buyers")]


@app.get("/overlaps")
async def overlaps():
    return await pipeline.refresh_overlaps()


@app.post("/overlaps/{overlap_id}/combine")
async def combine(overlap_id: str, actor: str = "buyer"):
    if not await store.get("overlap_alerts", overlap_id):
        raise HTTPException(404, "Overlap not found")
    return await pipeline.combine_overlap(overlap_id, actor)


@app.get("/notes")
async def list_notes():
    return await store.list("notes")


@app.post("/notes")
async def add_note(body: NoteCreate):
    note = {"id": pipeline.new_id("note"), **body.model_dump(), "created_at": now_iso()}
    if note.get("material_canonical"):
        note["material_canonical"] = note["material_canonical"].strip().lower()
    await store.insert("notes", note)
    await log(body.author, "human", f"Added note{' on ' + body.supplier if body.supplier else ''}")
    return note


@app.get("/activity")
async def activity(limit: int = 50):
    rows = await store.list("activity")
    return sorted(rows, key=lambda r: r["created_at"], reverse=True)[:limit]
