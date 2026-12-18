// Thin client for the FastAPI backend. Base URL from NEXT_PUBLIC_API_URL.
import type {
  Activity, Buyer, MaterialComparison, Note, Order, Overlap, Plan, PurchaseOrder, Shipment, ShippingView, Supplier,
} from "./types";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { Authorization: "Bearer " + sessionStorage.getItem("buyerToken"), "Content-Type": "application/json", ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json() as Promise<T>;
}

export const api = {
  me: () => call<{buyer_id: string}>("/me"),
  tick: () => call("/calls/tick", { method: "POST" }),
  suppliers: () => call<(Supplier & {id: string; materials: string[]; checked_at: string})[]>("/suppliers"),
  listOrders: () => call<Order[]>("/orders"),
  getOrder: (id: string) => call<Order>(`/orders/${id}`),
  createOrder: (body: {
    customer: string; product: string; quantity: number; due_date: string;
    buyer_id: string; location?: string;
  }) => call<Order>("/orders", { method: "POST", body: JSON.stringify(body) }),
  plan: (id: string) => call<Plan>(`/orders/${id}/plan`),
  sourceMaterial: (id: string, materialId: string) =>
    call<unknown>(`/orders/${id}/materials/${materialId}/source`, { method: "POST" }),
  editPlan: (id: string, buyer: string,
    materials: { material_id: string; spec?: string; suppliers?: Supplier[] }[]) =>
    call<Plan>(`/orders/${id}/plan?buyer=${encodeURIComponent(buyer)}`, {
      method: "PUT", body: JSON.stringify({ materials }),
    }),
  approve: (id: string, buyer: string) =>
    call<Order>(`/orders/${id}/approve?buyer=${encodeURIComponent(buyer)}`, { method: "POST" }),
  comparison: (id: string) =>
    call<{ order_id: string; materials: MaterialComparison[] }>(`/orders/${id}/comparison`),
  select: (id: string, buyer: string, selections: { material_id: string; quote_id: string }[]) =>
    call<PurchaseOrder[]>(`/orders/${id}/selections?buyer=${encodeURIComponent(buyer)}`, {
      method: "POST", body: JSON.stringify({ selections }),
    }),
  setStatus: (id: string, purchase_order_id: string, status: "shipped" | "delivered") =>
    call<Order>(`/orders/${id}/status`, { method: "POST", body: JSON.stringify({ purchase_order_id, status }) }),
  board: () => call<Buyer[]>("/team/board"),
  overlaps: () => call<Overlap[]>("/overlaps"),
  combine: (id: string, actor: string) =>
    call<Overlap>(`/overlaps/${id}/combine?actor=${encodeURIComponent(actor)}`, { method: "POST" }),
  notes: () => call<Note[]>("/notes"),
  addNote: (body: { author: string; body: string; supplier?: string }) =>
    call<Note>("/notes", { method: "POST", body: JSON.stringify(body) }),
  activity: () => call<Activity[]>("/activity"),
  shipping: () => call<ShippingView>("/shipping"),
  club: (material_ids: string[]) =>
    call<Shipment>("/shipments", { method: "POST", body: JSON.stringify({ material_ids }) }),
};
