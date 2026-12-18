"""Data contracts shared by every agent and endpoint.

This file is the single source of truth for the JSON that moves between
agents, the database and the dashboard. docs/CONTRACTS.md describes the same
shapes in prose. If you change a model here, update CONTRACTS.md and the
TypeScript types in web/lib/types.ts in the same commit.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class OrderStatus(str, Enum):
    new = "new"
    planning = "planning"
    awaiting_approval = "awaiting_approval"
    sourcing = "sourcing"
    calling = "calling"
    comparing = "comparing"
    awaiting_pick = "awaiting_pick"
    ordered = "ordered"
    shipped = "shipped"
    delivered = "delivered"
    paid = "paid"
    failed = "failed"


class CallStatus(str, Enum):
    queued = "queued"
    pending = "pending"
    completed = "completed"
    no_answer = "no_answer"
    failed = "failed"


# ---------- inputs from the dashboard ----------

class OrderCreate(BaseModel):
    customer: str = Field(examples=["BMW"])
    product: str = Field(examples=["500 bracket assemblies"])
    quantity: float = Field(gt=0, allow_inf_nan=False, examples=[500])
    due_date: date
    buyer_id: str = Field(examples=["buyer-a"])
    location: str = Field(default="Vienna, Austria")
    notes: Optional[str] = None


class Selection(BaseModel):
    material_id: str
    quote_id: str


class SelectionRequest(BaseModel):
    selections: list[Selection]


class SupplierIn(BaseModel):
    name: str
    phone: str = ""
    location: str = ""
    source_url: Optional[str] = None
    previous_orders: int = 0


class MaterialPlanEdit(BaseModel):
    material_id: str
    spec: Optional[str] = None
    suppliers: Optional[list[SupplierIn]] = Field(default=None, description="Full list in call order; omit to keep")


class PlanEdit(BaseModel):
    materials: list[MaterialPlanEdit]


class StatusUpdate(BaseModel):
    purchase_order_id: str
    status: OrderStatus  # only shipped or delivered are accepted


class NoteCreate(BaseModel):
    author: str
    body: str
    supplier: Optional[str] = None
    material_canonical: Optional[str] = None


# ---------- agent outputs ----------

class Material(BaseModel):
    """Produced by the master agent (plan)."""
    id: str
    order_id: str
    name: str
    canonical_name: str = Field(description="Lowercase, normalised; used for overlaps and quote reuse")
    qty: float
    unit: str
    needed_by: date
    spec: Optional[str] = Field(default=None, description="Exact requirement the supplier must confirm, e.g. '8 mm diameter, tensile strength 1000 kg'")
    search_brief: Optional[str] = Field(default=None, description="Master agent's brief: what supplier to look for")
    suppliers: list["Supplier"] = Field(default_factory=list, description="Material agent's list; after approval, the call order")
    sourcing_status: str = Field(default="pending", description="pending | running | done | failed")
    sourcing_started_at: Optional[datetime] = None


class Supplier(BaseModel):
    """Produced by a material agent (search)."""
    supplier_id: Optional[str] = None
    verification_status: Optional[str] = None
    product_url: Optional[str] = None
    evidence: Optional[str] = None
    name: str
    phone: str
    location: str
    source_url: Optional[str] = None
    previous_orders: int = Field(default=0, description="How often we ordered this material from them before")


class CallJob(BaseModel):
    """Sent to Mazed by a material agent."""
    id: str
    order_id: str
    material_id: str
    supplier: Supplier
    material_name: str
    spec: Optional[str] = None
    qty: float
    unit: str
    needed_by: date
    status: CallStatus = CallStatus.queued
    started_at: Optional[datetime] = None


class CallResult(BaseModel):
    """Posted back by Mazed to POST /webhooks/mazed."""
    call_id: str
    status: CallStatus
    can_supply: Optional[bool] = None
    unit_price_eur: Optional[float] = None
    total_price_eur: Optional[float] = None
    delivery_date: Optional[date] = None
    lead_time_days: Optional[int] = None
    payment_terms: Optional[str] = None
    min_order_qty: Optional[str] = None
    quote_valid_until: Optional[date] = None
    alternative_spec: Optional[str] = None
    notes: Optional[str] = None
    summary: Optional[str] = None
    transcript: Optional[str] = None


class Quote(BaseModel):
    id: str
    order_id: str
    material_id: str
    material_canonical: str
    supplier: str
    phone: str
    can_supply: bool = False
    mock_source: Optional[bool] = None
    eligible: bool = False
    unit_price_eur: Optional[float]
    total_price_eur: Optional[float] = None
    delivery_date: Optional[date]
    lead_time_days: Optional[int]
    payment_terms: Optional[str]
    min_order_qty: Optional[str]
    quote_valid_until: Optional[date] = None
    alternative_spec: Optional[str] = None
    notes: Optional[str] = None
    summary: Optional[str]
    quoted_at: datetime
    reused: bool = False


class RankedQuote(BaseModel):
    quote_id: str
    rank: int
    reason: str


class MaterialComparison(BaseModel):
    material_id: str
    material_name: str
    qty: float
    unit: str
    quotes: list[Quote]
    ranking: list[RankedQuote]
    recommended_quote_id: Optional[str]


class Comparison(BaseModel):
    order_id: str
    materials: list[MaterialComparison]


class PurchaseOrder(BaseModel):
    id: str
    order_id: str
    material_id: str
    quote_id: str
    material_canonical: str
    supplier: str
    amount_eur: float
    tx_hash: Optional[str] = None
    chain_order_id: Optional[int] = None
    status: OrderStatus = OrderStatus.ordered


class Order(BaseModel):
    id: str
    customer: str
    product: str
    quantity: float
    due_date: date
    buyer_id: str
    location: str
    status: OrderStatus
    created_at: datetime
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    materials: list[Material] = []
    purchase_orders: list[PurchaseOrder] = []


class Note(BaseModel):
    id: str
    author: str
    body: str
    supplier: Optional[str]
    material_canonical: Optional[str]
    created_at: datetime


class Overlap(BaseModel):
    id: str
    canonical_name: str
    order_ids: list[str]
    buyer_ids: list[str]
    total_qty: float
    unit: str


class ClubRequest(BaseModel):
    material_ids: list[str] = Field(description="Material lines from 2+ orders at the same supplier")


class Shipment(BaseModel):
    """One order and one parcel at one supplier, covering lines from several orders."""
    id: str
    supplier: str
    supplier_location: str = ""
    material_ids: list[str]
    order_ids: list[str]
    buyer_ids: list[str]
    ship_by: date
    status: str = "planned"
    created_by: str
    created_at: Optional[datetime] = None


class Activity(BaseModel):
    id: int
    actor: str
    actor_type: str  # "human" or "agent"
    order_id: Optional[str]
    action: str
    created_at: datetime


class Buyer(BaseModel):
    id: str
    name: str


Material.model_rebuild()
