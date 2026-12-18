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
 "ranking": [{"quote_id": "q-…", "rank": 1, "reason": "Cheapest, 7 days lead time"}],
 "recommended_quote_id": "q-…"}
```

`canonical_name` is lowercase and generic. Overlap checks and quote reuse match on it.

## Supplier (material agent output)

```json
{"name": "Donau Metall GmbH", "phone": "+43100000000", "location": "Vienna, Austria",
 "source_url": "https://…"}
```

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
 "supplier": "Donau Metall GmbH", "amount_eur": 10325.0, "tx_hash": "0x…",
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
