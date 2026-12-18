// Mirrors api/app/models.py. Change both in the same commit.

export type OrderStatus =
  | "new" | "planning" | "awaiting_approval" | "sourcing" | "calling" | "comparing" | "awaiting_pick"
  | "ordered" | "shipped" | "delivered" | "paid" | "failed";

export interface Material {
  id: string;
  order_id: string;
  name: string;
  canonical_name: string;
  qty: number;
  unit: string;
  needed_by: string;
  spec: string | null;
  search_brief: string | null;
  sourcing_status?: "pending" | "running" | "done" | "failed";
  recommended_quote_id: string | null;
}

export interface Quote {
  id: string;
  material_id: string;
  supplier: string;
  phone: string;
  can_supply: boolean;
  eligible: boolean;
  mock_source: boolean | null;
  unit_price_eur: number | null;
  total_price_eur: number | null;
  delivery_date: string | null;
  lead_time_days: number | null;
  payment_terms: string | null;
  min_order_qty: string | null;
  quote_valid_until: string | null;
  alternative_spec: string | null;
  notes: string | null;
  summary: string | null;
  quoted_at: string;
  reused: boolean;
}

export interface RankedQuote { quote_id: string; rank: number; reason: string }

export interface MaterialComparison {
  material_id: string;
  material_name: string;
  qty: number;
  unit: string;
  quotes: Quote[];
  ranking: RankedQuote[];
  recommended_quote_id: string | null;
}

export interface PurchaseOrder {
  id: string;
  material_id: string;
  material_canonical: string;
  supplier: string;
  amount_eur: number;
  tx_hash: string | null;
  explorer_url?: string;
  status: OrderStatus;
}

export interface CallJob {
  id: string;
  material_name: string;
  supplier: { name: string; phone: string; previous_orders?: number };
  started_at?: string | null;
  status: "queued" | "pending" | "completed" | "no_answer" | "failed";
}

export interface Order {
  id: string;
  customer: string;
  product: string;
  quantity: number;
  due_date: string;
  buyer_id: string;
  location: string;
  status: OrderStatus;
  created_at: string;
  approved_by?: string | null;
  approved_at?: string | null;
  materials?: Material[];
  purchase_orders?: PurchaseOrder[];
  calls?: CallJob[];
}

export interface Buyer { id: string; name: string; orders: Order[] }

export interface Overlap {
  id: string;
  canonical_name: string;
  order_ids: string[];
  buyer_ids: string[];
  total_qty: number;
  unit: string;
  combined: boolean;
}

export interface Note {
  id: string;
  author: string;
  body: string;
  supplier: string | null;
  material_canonical: string | null;
  created_at: string;
}

export interface Activity {
  id: number;
  actor: string;
  actor_type: "human" | "agent";
  order_id: string | null;
  action: string;
  created_at: string;
}

export interface Supplier {
  supplier_id?: string;
  verification_status?: string;
  product_url?: string | null;
  evidence?: string | null;
  name: string;
  phone: string;
  location?: string;
  source_url?: string | null;
  previous_orders?: number;
}

export interface PlanMaterial {
  id: string;
  name: string;
  canonical_name: string;
  qty: number;
  unit: string;
  needed_by: string;
  spec: string | null;
  search_brief: string | null;
  suppliers: Supplier[];
}

export interface Plan { order_id: string; status: OrderStatus; materials: PlanMaterial[] }

// Club orders: who orders what from where, and lines that can share one parcel.
export interface ShippingLine {
  material_id: string; order_id: string; customer: string; buyer_id: string; order_status: OrderStatus;
  material: string; canonical_name: string; qty: number; unit: string; needed_by: string;
  supplier: string | null; supplier_location: string;
  stage: "ordered" | "quoted" | "candidate" | "searching";
  candidates: string[]; shipment_id: string | null;
}
export interface Club {
  supplier: string; supplier_location: string; material_ids: string[]; order_ids: string[];
  buyer_ids: string[]; ship_by: string; same_product: string[]; lines: ShippingLine[];
}
export interface ProductMatch {
  canonical_name: string; total_qty: number; unit: string; order_ids: string[]; buyer_ids: string[];
  common_suppliers: string[]; lines: ShippingLine[];
}
export interface Shipment {
  id: string; supplier: string; supplier_location: string; material_ids: string[]; order_ids: string[];
  buyer_ids: string[]; ship_by: string; status: string; created_by: string; created_at?: string;
}
export interface ShippingView { lines: ShippingLine[]; clubs: Club[]; product_matches: ProductMatch[]; shipments: Shipment[] }
