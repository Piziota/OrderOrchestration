"use client";
// Orders page: create an order (this starts the agents) and list all orders.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Order } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

const BUYERS = ["buyer-a", "buyer-b", "buyer-c", "buyer-d"];

export default function OrdersPage() {
  const router = useRouter();
  const [orders, setOrders] = useState<Order[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState({
    customer: "BMW", product: "Bracket assemblies", quantity: "500",
    due_date: "2027-02-15", buyer_id: "buyer-a", location: "Vienna, Austria",
  });

  useEffect(() => { api.listOrders().then(setOrders).catch((e) => setError(String(e))); }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const quantity = Number(form.quantity);
    if (!form.customer || !form.product || !quantity || quantity <= 0) {
      setError("Fill in customer, product and a quantity above 0.");
      return;
    }
    setBusy(true); setError("");
    try {
      const order = await api.createOrder({ ...form, quantity });
      router.push(`/orders/${order.id}`);
    } catch (err) {
      setError(String(err)); setBusy(false);
    }
  }

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    { setForm({ ...form, [k]: e.target.value }); setError(""); };

  return (
    <div className="grid cols-2">
      <form className="card" onSubmit={submit}>
        <h1>New order</h1>
        <label>Customer</label><input value={form.customer} onChange={set("customer")} />
        <label>Product</label><input value={form.product} onChange={set("product")} />
        <label>Quantity</label><input type="number" value={form.quantity} onChange={set("quantity")} />
        <label>Due date</label><input type="date" value={form.due_date} onChange={set("due_date")} />
        <label>Location</label><input value={form.location} onChange={set("location")} />
        <label>Buyer</label>
        <select value={form.buyer_id} onChange={set("buyer_id")}>
          {BUYERS.map((b) => <option key={b}>{b}</option>)}
        </select>
        <div style={{ marginTop: 16 }}>
          <button disabled={busy}>{busy ? "Master agent is planning (up to ~1 min)…" : "Plan and find suppliers"}</button>
        </div>
        {error && <p className="error">{error}</p>}
      </form>
      <div className="card">
        <h1>Orders</h1>
        {orders.length === 0 && <p className="muted">No orders yet.</p>}
        <table><tbody>
          {orders.map((o) => (
            <tr key={o.id}>
              <td><Link href={`/orders/${o.id}`}>{o.customer}</Link><div className="muted">{o.product}</div></td>
              <td>{o.buyer_id}</td>
              <td><StatusBadge status={o.status} /></td>
            </tr>
          ))}
        </tbody></table>
      </div>
    </div>
  );
}
