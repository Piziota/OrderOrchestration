# Data contracts

The JSON shapes that move between agents, the database and the dashboard. Source of truth: `api/app/models.py`. TypeScript copy: `web/lib/types.ts`. Change all three together.

## Buyer workflow

Send `Authorization: Bearer <token>` on team endpoints. `GET /me` returns `buyer_id`. Creation runs planning and supplier search before returning `awaiting_approval`. `POST /orders/{id}/approve` accepts no body and moves the order through `sourcing`, `calling`, `comparing` and `awaiting_pick`. `POST /calls/tick` services the shared queue.

Completed callbacks require explicit `can_supply` and at least one positive EUR amount for an affirmative response. Use JSON numbers or unambiguous EUR strings. Send `1500.00` instead of `"1,500"`. When both prices are provided, unit price times quantity must match the total rounded to cents. Only `completed`, `failed` and `no_answer` terminate jobs.

Quotes store `mock_source` (boolean, null for legacy data). Comparison adds `eligible` at read time. Selection requires exactly one eligible quote for each material. For `POST /orders/{id}/status`, send `{"purchase_order_id":"po-…","status":"shipped"}` and later `delivered` for that same ID. The parent stays ordered while any PO is ordered and becomes paid only after every simulated delivery.

## Order (`orders` table)

```json
{"id": "ord-1a2b3c4d", "customer": "BMW", "product": "Bracket assemblies", "quantity": 500,
 "due_date": "2027-02-15", "buyer_id": "buyer-a", "location": "Vienna, Austria",
 "status": "awaiting_pick", "approved_by": "buyer-a", "approved_at": "2026-12-18T14:01:00Z",
 "created_at": "2026-12-18T14:00:00Z"}
```

## Material (master agent output, `materials` table)

```json
{"id": "mat-…", "order_id": "ord-…", "name": "Steel sheet 2 mm", "canonical_name": "steel sheet 2mm",
 "qty": 3500, "unit": "kg", "needed_by": "2027-02-15",
 "spec": "Cold-rolled DC01, 2 mm thick, tolerance +/-0.1 mm",
 "search_brief": "Steel service centre with cold-rolled DC01 sheet 2 mm, cut to size",
 "suppliers": [{"name": "Donau Metall GmbH", "phone": "+43…", "location": "Vienna",
                "source_url": "https://…", "previous_orders": 1}],
 "ranking": [{"quote_id": "q-…", "rank": 1, "reason": "Cheapest, 7 days lead time"}],
 "recommended_quote_id": "q-…"}
```

`suppliers` is the material agent's list; the buyer may edit it before approval, and its order is the call order. `canonical_name` is lowercase and generic. Overlap checks, quote reuse and supplier history match on it. `search_brief` is the master agent's instruction to the material agent: what kind of supplier to look for.

## Plan edit (buyer, `PUT /orders/{id}/plan`)

```json
{"materials": [{"material_id": "mat-…", "spec": "DC04, 2 mm",
                "suppliers": [{"name": "Donau Metall GmbH", "phone": "+43…"}]}]}
```

Omit `spec` or `suppliers` to keep them. `suppliers` replaces the whole list. Only allowed while the order is `awaiting_approval`.

## Supplier (material agent output)

```json
{"name": "Donau Metall GmbH", "phone": "+43100000000", "location": "Vienna, Austria",
 "source_url": "https://…", "previous_orders": 2}
```

`previous_orders` > 0 means the supplier came from our own purchase history for this material, not from web search.

## Call job (sent to Mazed, `call_jobs` table)

```json
{"id": "call-…", "order_id": "ord-…", "material_id": "mat-…", "supplier": {…Supplier},
 "material_name": "Steel sheet 2 mm", "spec": "Cold-rolled DC01, 2 mm thick", "qty": 3500, "unit": "kg", "needed_by": "2027-02-15",
 "status": "pending"}
```

`started_at` is nullable until dispatch. `status`: `queued` · `pending` · `completed` · `no_answer` · `failed`. The `id` travels to Mazed as metadata and comes back as `call_id`.

## Call result (Mazed webhook, after `mazed.parse_webhook`)

```json
{"call_id": "call-…", "status": "completed", "can_supply": true,
 "unit_price_eur": 2.95, "total_price_eur": 10325.0,
 "delivery_date": "2027-01-10", "lead_time_days": 15,
 "payment_terms": "50% advance, 50% 30 days after delivery",
 "min_order_qty": "500 kg", "quote_valid_until": "2027-01-17",
 "alternative_spec": null, "notes": "3.1 certificate included",
 "summary": "Can supply to spec, 15 days, 50/50.", "transcript": "…"}
```

These are the fields to configure as post-call data extraction in Mazed, with these exact names. Either price is enough; the backend computes the other from the quantity. `can_supply: false` means the supplier cannot meet the spec (then `alternative_spec` says what they offered); such quotes are never recommended or orderable.

## Quote (`quotes` table)

Call result fields plus `id`, `order_id`, `material_id`, `material_canonical`, `supplier`, `phone`, `quoted_at`, `reused` (true when copied from an earlier order).

## Purchase order (`purchase_orders` table)

```json
{"id": "po-…", "order_id": "ord-…", "material_id": "mat-…", "quote_id": "q-…",
 "material_canonical": "steel sheet 2mm", "supplier": "Donau Metall GmbH", "amount_eur": 10325.0, "tx_hash": "0x…",
 "chain_order_id": 7, "status": "ordered"}
```

## Overlap (`overlap_alerts` table)

```json
{"id": "ovl-…", "canonical_name": "steel sheet 2mm", "order_ids": ["ord-1", "ord-2"],
 "buyer_ids": ["buyer-a", "buyer-b"], "total_qty": 7000, "unit": "kg", "combined": false}
```

## Note (`notes` table)

```json
{"id": "note-…", "author": "buyer-a", "body": "Always 5 days late", "supplier": "Donau Metall GmbH",
 "material_canonical": null, "created_at": "…"}
```

## Activity (`activity` table)

```json
{"id": 42, "actor": "Material agent (Steel sheet 2 mm)", "actor_type": "agent",
 "order_id": "ord-…", "action": "Found 3 suppliers", "created_at": "…"}
```

## Supplier history (computed by `pipeline.supplier_history`, not a table)

```json
{"Donau Metall GmbH": {"supplier": "Donau Metall GmbH", "phone": "+43…", "orders": 2,
  "last_unit_price_eur": 2.95, "last_order_id": "ord-…"}}
```

Built from `purchase_orders` for one `material_canonical`. Material agents put these suppliers first; the compare step passes it to Grok.

## Supplier directory

GET /suppliers requires a buyer bearer token. It returns an array with id, name,
phone, location, source_url, verification_status, origin, checked_at and materials
(distinct canonical names). A supplier ID is derived from source mode, normalized
company name and website host. Alternate domains and name variants may need review.
A supplier_materials row stores supplier_id, material, destination, spec, product_url,
evidence and seen_at. The contact source is separate from product evidence.

Material plans include supplier_id, product_url, evidence and verification_status.
The API preserves matching contacts during edits and labels additions manual.
Only phone_matched entries or mock fixtures from the matching mode are reused
for up to 30 days with matching material, spec and destination. The unconfirmed
status never establishes supplier identity. The allowlist still governs all calls.


## Club orders (`GET /shipping`, `POST /shipments`)

`GET /shipping` returns:
- `lines`: one row per material line in active orders: `material_id, order_id, customer, buyer_id, order_status, material, canonical_name, qty, unit, needed_by, supplier, supplier_location, stage, candidates, shipment_id`.
  `stage` says where the supplier comes from: `ordered` (purchase order), `quoted` (cheapest quote that can supply), `candidate` (material agent's first supplier), `searching` (none yet).
- `clubs`: groups of 2+ orders at the same supplier, not yet in a parcel: `supplier, supplier_location, material_ids, order_ids, buyer_ids, ship_by` (earliest needed_by), `same_product` (canonical names needed by 2+ of those orders), `lines`.
- `product_matches`: the same canonical material in 2+ orders at different suppliers: `canonical_name, total_qty, unit, order_ids, buyer_ids, common_suppliers` (on every order's list), `lines`.
- `shipments`: clubbed parcels, newest first.

`POST /shipments` with `{"material_ids": [...]}` creates a **Shipment**: `id, supplier, supplier_location, material_ids, order_ids, buyer_ids, ship_by, status ("planned"), created_by, created_at`.
Rules: 2+ lines, from 2+ orders, all at the same supplier, none already in a parcel. Writes an activity row.
