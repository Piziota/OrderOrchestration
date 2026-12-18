"use client";
// Club orders: every buyer sees who is ordering what from which supplier, and can
// put lines from several orders at the same supplier into one order and one parcel.
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { ShippingLine, ShippingView } from "@/lib/types";

const STAGE: Record<ShippingLine["stage"], string> = {
  ordered: "ordered", quoted: "best quote", candidate: "proposed", searching: "searching",
};

function Lines({ lines }: { lines: ShippingLine[] }) {
  return (
    <table>
      <thead><tr><th>Buyer</th><th>Customer</th><th>Material</th><th>Qty</th><th>Needed by</th></tr></thead>
      <tbody>
        {lines.map((l) => (
          <tr key={l.material_id}>
            <td>{l.buyer_id}</td>
            <td><Link href={`/orders/${l.order_id}`}>{l.customer}</Link></td>
            <td>{l.material}</td>
            <td>{l.qty} {l.unit}</td>
            <td>{l.needed_by}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function ShippingPage() {
  const [view, setView] = useState<ShippingView | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try { setView(await api.shipping()); } catch (e) { setError(String(e)); }
  }, []);

  useEffect(() => {
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [load]);

  async function club(ids: string[], key: string) {
    setBusy(key); setError("");
    try { await api.club(ids); await load(); } catch (e) { setError(String(e)); } finally { setBusy(""); }
  }

  if (!view) return <p className="muted">{error || "Loading…"}</p>;

  return (
    <div>
      <h1>Club orders</h1>
      <p className="muted">
        Who in the team is ordering what, and from where. When two or more orders buy from the same supplier,
        put them into one order and one parcel.
      </p>
      {error && <p className="error">{error}</p>}

      <h2>Can be shipped together</h2>
      {view.clubs.length === 0 && <p className="muted">No two open orders use the same supplier right now.</p>}
      <div className="grid cols-2">
        {view.clubs.map((c) => (
          <div className="card alert" key={c.supplier}>
            <strong>{c.supplier}</strong>{c.supplier_location && <span className="muted"> · {c.supplier_location}</span>}
            <p className="muted">
              {c.order_ids.length} orders · buyers {c.buyer_ids.join(", ")} · ship by {c.ship_by}
              {c.same_product.length > 0 && <> · <span className="badge warn">same product: {c.same_product.join(", ")}</span></>}
            </p>
            <Lines lines={c.lines} />
            <div style={{ marginTop: 10 }}>
              <button disabled={busy === c.supplier} onClick={() => club(c.material_ids, c.supplier)}>
                {busy === c.supplier ? "Clubbing…" : "Club into one parcel"}
              </button>
            </div>
          </div>
        ))}
      </div>

      {view.product_matches.length > 0 && (
        <>
          <h2>Same product, different suppliers</h2>
          <p className="muted">Pick the same supplier on these orders to ship them together.</p>
          <div className="grid cols-2">
            {view.product_matches.map((p) => (
              <div className="card" key={p.canonical_name}>
                <strong>{p.canonical_name}</strong>: {p.total_qty} {p.unit} across {p.order_ids.length} orders
                <p className="muted">
                  Buyers {p.buyer_ids.join(", ")} ·{" "}
                  {p.common_suppliers.length
                    ? <>both lists have: <strong>{p.common_suppliers.join(", ")}</strong></>
                    : "no supplier in common yet"}
                </p>
                <Lines lines={p.lines} />
              </div>
            ))}
          </div>
        </>
      )}

      <h2>Clubbed parcels</h2>
      {view.shipments.length === 0 && <p className="muted">Nothing clubbed yet.</p>}
      {view.shipments.length > 0 && (
        <table className="card">
          <thead><tr><th>Supplier</th><th>Orders</th><th>Buyers</th><th>Ship by</th><th>Status</th><th>By</th></tr></thead>
          <tbody>
            {view.shipments.map((s) => (
              <tr key={s.id}>
                <td>{s.supplier}{s.supplier_location && <span className="muted"> · {s.supplier_location}</span>}</td>
                <td>{s.order_ids.map((id) => <div key={id}><Link href={`/orders/${id}`}>{id}</Link></div>)}</td>
                <td>{s.buyer_ids.join(", ")}</td>
                <td>{s.ship_by}</td>
                <td><span className="badge good">{s.status}</span></td>
                <td>{s.created_by}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <h2>Who orders what from where</h2>
      {view.lines.length === 0 && <p className="muted">No open orders.</p>}
      {view.lines.length > 0 && (
        <table className="card">
          <thead>
            <tr><th>Supplier</th><th>Where</th><th>Material</th><th>Qty</th><th>Needed by</th><th>Buyer</th><th>Customer</th><th>Stage</th></tr>
          </thead>
          <tbody>
            {view.lines.map((l) => (
              <tr key={l.material_id}>
                <td>{l.supplier ?? <span className="muted">not found yet</span>}</td>
                <td className="muted">{l.supplier_location}</td>
                <td>{l.material}</td>
                <td>{l.qty} {l.unit}</td>
                <td>{l.needed_by}</td>
                <td>{l.buyer_id}</td>
                <td><Link href={`/orders/${l.order_id}`}>{l.customer}</Link></td>
                <td>
                  <span className={`badge ${l.stage === "ordered" ? "good" : ""}`}>{STAGE[l.stage]}</span>
                  {l.shipment_id && <> <span className="badge good">in parcel</span></>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
