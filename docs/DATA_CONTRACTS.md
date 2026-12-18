# Data contracts

The JSON shapes that move between agents, the database and the dashboard. Source of truth: `api/app/models.py`. TypeScript copy: `web/lib/types.ts`. Change all three together.

## Order (`orders` table)

```json
{"id": "ord-1a2b3c4d", "customer": "BMW", "product": "Bracket assemblies", "quantity": 500,
 "due_date": "2027-02-15", "buyer_id": "buyer-a", "location": "Vienna, Austria",
 "status": "awaiting_pick", "created_at": "2026-12-18T14:00:00Z"}
```

## Material (master agent output, `materials` table)

```json
{"id": "mat-…", "order_id": "ord-…", "name": "Steel sheet 2 mm", "canonical_name": "steel sheet 2mm",
 "qty": 3500, "unit": "kg", "needed_by": "2027-02-15",
 "search_brief": "Steel service centre with cold-rolled DC01 sheet 2 mm, cut to size",
 "ranking": [{"quote_id": "q-…", "rank": 1, "reason": "Cheapest, 7 days lead time"}],
 "recommended_quote_id": "q-…"}
```

`canonical_name` is lowercase and generic. Overlap checks, quote reuse and supplier history match on it. `search_brief` is the master agent's instruction to the material agent: what kind of supplier to look for.

## Supplier (material agent output)

```json
{"name": "Donau Metall GmbH", "phone": "+43100000000", "location": "Vienna, Austria",
 "source_url": "https://…", "previous_orders": 2}
```

`previous_orders` > 0 means the supplier came from our own purchase history for this material, not from web search.

## Call job (sent to Mazed, `call_jobs` table)

```json
{"id": "call-…", "order_id": "ord-…", "material_id": "mat-…", "supplier": {…Supplier},
 "material_name": "Steel sheet 2 mm", "qty": 3500, "unit": "kg", "needed_by": "2027-02-15",
 "status": "pending"}
```

`status`: `pending` · `completed` · `no_answer` · `failed`. The `id` travels to Mazed as metadata and comes back as `call_id`.

## Call result (Mazed webhook, after `mazed.parse_webhook`)

```json
{"call_id": "call-…", "status": "completed", "unit_price_eur": 2.95,
 "delivery_date": "2027-01-10", "lead_time_days": 10, "payment_terms": "Net 30",
 "min_order_qty": "500 kg", "summary": "Can deliver in 10 days, net 30.", "transcript": "…"}
```

## Quote (`quotes` table)

Call result fields plus `id`, `order_id`, `material_id`, `material_canonical`, `supplier`, `phone`, `quoted_at`, `reused` (true when copied from an earlier order).

## Purchase order (`purchase_orders` table)

```json
{"id": "po-…", "order_id": "ord-…", "material_id": "mat-…", "quote_id": "q-…",
 "material_canonical": "steel sheet 2mm", "supplier": "Donau Metall GmbH", "amount_eur": 10325.0, "tx_hash": "0x…",
 "chain_order_id": 7, "status": "ordered"}
```

## Overlap (`overlaps` table)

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
