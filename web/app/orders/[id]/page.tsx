"use client";
// Order page: live status, supplier comparison, pick one quote per material,
// then demo buttons for shipped / delivered (releases escrow).
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { MaterialComparison, Order } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";
import { ApprovalPanel } from "@/components/ApprovalPanel";

export default function OrderPage() {
  const { id } = useParams<{ id: string }>();
  const [order, setOrder] = useState<Order | null>(null);
  const [comp, setComp] = useState<MaterialComparison[]>([]);
  const [picks, setPicks] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const o = await api.getOrder(id);
      setOrder(o);
      const c = await api.comparison(id);
      setComp(c.materials);
      setPicks((p) => Object.keys(p).length ? p : Object.fromEntries(
        c.materials.filter((m) => m.recommended_quote_id).map((m) => [m.material_id, m.recommended_quote_id!])));
    } catch (e) { setError(String(e)); }
  }, [id]);

  useEffect(() => {
    load();
    const tick = setInterval(() => {
      if (order?.status === "calling") api.tick().catch(e => setError(String(e)));
    }, 30000);
    const t = setInterval(load, 4000); // poll while calls are running
    return () => { clearInterval(t); clearInterval(tick); };
  }, [load, order?.status]);

  // Start one material agent per material, in parallel, each its own request
  // (each gets the host's full time limit). The backend skips finished ones.
  const started = useRef<Set<string>>(new Set());
  useEffect(() => {
    if (order?.status !== "sourcing" || order.buyer_id !== sessionStorage.getItem("buyerId")) return;
    for (const m of order.materials ?? []) {
      if (m.sourcing_status === "pending" && !started.current.has(m.id)) {
        started.current.add(m.id);
        api.sourceMaterial(order.id, m.id).then(load).catch((e) => setError(String(e)));
      }
    }
  }, [order, load]);

  async function placeOrder() {
    const selections = comp.map((m) => ({ material_id: m.material_id, quote_id: picks[m.material_id] }));
    if (selections.some((s) => !s.quote_id)) { setError("Pick one supplier for every material."); return; }
    setBusy(true); setError("");
    try { await api.select(id, order?.buyer_id ?? "buyer", selections); await load(); }
    catch (e) { setError(String(e)); }
    setBusy(false);
  }

  async function advance(po: string, status: "shipped" | "delivered") {
    setBusy(true);
    try { await api.setStatus(id, po, status); await load(); } catch (e) { setError(String(e)); }
    setBusy(false);
  }

  if (!order) return <p className="muted">{error || "Loading…"}</p>;
  const mine = order.buyer_id === sessionStorage.getItem("buyerId");
  const rankOf = (m: MaterialComparison, qid: string) => m.ranking.find((r) => r.quote_id === qid);
  const specOf = (materialId: string) => order.materials?.find((x) => x.id === materialId)?.spec;

  return (
    <div>
      <div className="row"><h1>{order.customer}: {order.product}</h1><StatusBadge status={order.status} /></div>
      <p className="muted">{order.quantity} units, due {order.due_date}, buyer {order.buyer_id}</p>

      {mine && order.status === "awaiting_approval" &&
        <ApprovalPanel orderId={order.id} buyer={order.buyer_id} onApproved={load} />}
      {!mine && <p className="muted">Only the assigned buyer can make changes.</p>}
      {order.calls && order.calls.length > 0 && (
        <p className="muted">
          Calls: {order.calls.filter((c) => !["pending", "queued"].includes(c.status)).length}/{order.calls.length} finished
        </p>
      )}

      {order.calls && order.calls.length > 0 && <details>
        <summary>Call details</summary>
        <ul>{order.calls.map(c => <li key={c.id}>{c.material_name} · {c.supplier.name} · {c.status.replace("_", " ")}</li>)}</ul>
      </details>}
      {order.status === "planning" && (
        <p className="muted">Master agent is splitting the order into materials and specs…</p>
      )}
      {order.status === "sourcing" && (
        <div className="card" style={{ marginTop: 16 }}>
          <strong>Material agents are searching for suppliers</strong>
          <p className="muted">Each search can take 1 to 4 minutes. You approve the lists before anyone is called.</p>
          <table><tbody>
            {(order.materials ?? []).map((m) => (
              <tr key={m.id}>
                <td>{m.name}<div className="muted">{m.spec}</div></td>
                <td><span className={`badge ${m.sourcing_status === "done" ? "good" : m.sourcing_status === "failed" ? "warn" : ""}`}>
                  {m.sourcing_status === "done" ? "suppliers found" : m.sourcing_status === "failed" ? "search failed, add by hand"
                    : "searching…"}</span></td>
              </tr>
            ))}
          </tbody></table>
        </div>
      )}

      {!["planning", "sourcing", "awaiting_approval", "failed"].includes(order.status) && comp.map((m) => (
        <div className="card" key={m.material_id} style={{ marginTop: 16 }}>
          <h2 style={{ marginTop: 0 }}>{m.material_name} <span className="muted">{m.qty} {m.unit}</span></h2>
          {specOf(m.material_id) && <p className="muted" style={{ marginTop: -6 }}>Spec: {specOf(m.material_id)}</p>}
          {m.quotes.length === 0 ? <p className="muted">{order.status === "awaiting_pick" ? "No quotes received. Follow up manually." : "Waiting for supplier calls…"}</p> : (
            <table>
              <thead><tr><th></th><th>Supplier</th><th>EUR / {m.unit}</th><th>Total EUR</th>
                <th>Delivery</th><th>Payment</th><th>Min. order</th><th>Why</th></tr></thead>
              <tbody>
                {[...m.quotes].sort((a, b) => (rankOf(m, a.id)?.rank ?? 99) - (rankOf(m, b.id)?.rank ?? 99)).map((q) => (
                  <tr key={q.id}>
                    <td><input type="radio" name={m.material_id} style={{ width: "auto" }}
                      disabled={!mine || order.status !== "awaiting_pick" || !q.eligible}
                      checked={picks[m.material_id] === q.id}
                      onChange={() => setPicks({ ...picks, [m.material_id]: q.id })} /></td>
                    <td>{q.supplier} {q.id === m.recommended_quote_id && <span className="badge good">recommended</span>}
                      {q.reused && <span className="badge">reused quote</span>}
                      {!q.can_supply && <span className="badge warn">cannot supply</span>}
                      {q.quote_valid_until && <div className="muted">Valid through {q.quote_valid_until}</div>}
                      {q.can_supply && !q.eligible && <span className="badge warn">Unavailable</span>}
                      {q.notes && <div className="muted">{q.notes}</div>}</td>
                    <td>{q.unit_price_eur ?? "–"}</td>
                    <td>{q.total_price_eur != null ? q.total_price_eur.toFixed(2)
                      : q.unit_price_eur != null ? (q.unit_price_eur * m.qty).toFixed(2) : "–"}</td>
                    <td>{q.delivery_date ?? "–"}<div className="muted">{q.lead_time_days ? `${q.lead_time_days} days` : ""}</div></td>
                    <td>{q.payment_terms ?? "–"}</td>
                    <td>{q.min_order_qty ?? "–"}</td>
                    <td className="muted">{rankOf(m, q.id)?.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ))}

      <div className="row" style={{ marginTop: 20 }}>
        {mine && order.status === "awaiting_pick" && <button disabled={busy || !comp.length || comp.some(m => !m.quotes.some(q => q.id === picks[m.material_id] && q.eligible))} onClick={placeOrder}>Create simulated purchase orders</button>}
      </div>
      {error && <p className="error">{error}</p>}

      {order.purchase_orders && order.purchase_orders.length > 0 && (
        <div className="card" style={{ marginTop: 20 }}>
          <h2 style={{ marginTop: 0 }}>Purchase orders · simulated payments</h2>
          <table><tbody>
            {order.purchase_orders.map((po) => (
              <tr key={po.id}><td>{po.material_canonical}</td><td>{po.supplier}</td><td>EUR {po.amount_eur}</td>
                <td><StatusBadge status={po.status} /></td>
                <td>{mine && po.status === "ordered" && <button disabled={busy} onClick={() => advance(po.id, "shipped")}>Mark shipped</button>}
                {mine && po.status === "shipped" && <button disabled={busy} onClick={() => advance(po.id, "delivered")}>Confirm receipt</button>}</td>
                <td>{po.explorer_url ? <a href={po.explorer_url} target="_blank">transaction</a> : "–"}</td></tr>
            ))}
          </tbody></table>
        </div>
      )}
    </div>
  );
}
