"use client";
// Human approval gate: the buyer checks each material's spec and supplier list,
// edits them, and approves. Only then does the backend let Mazed call anyone.
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { PlanMaterial, Supplier } from "@/lib/types";

export function ApprovalPanel({ orderId, buyer, onApproved }: {
  orderId: string; buyer: string; onApproved: () => void;
}) {
  const [materials, setMaterials] = useState<PlanMaterial[] | null>(null);
  const [adding, setAdding] = useState<Record<string, Supplier>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.plan(orderId).then((p) => setMaterials(p.materials)).catch((e) => setError(String(e)));
  }, [orderId]); // load once: polling must not overwrite the buyer's edits

  if (!materials) return <p className="muted">{error || "Loading supplier lists…"}</p>;

  const update = (id: string, patch: Partial<PlanMaterial>) =>
    setMaterials(materials.map((m) => (m.id === id ? { ...m, ...patch } : m)));

  const move = (m: PlanMaterial, i: number, dir: -1 | 1) => {
    const list = [...m.suppliers];
    const j = i + dir;
    if (j < 0 || j >= list.length) return;
    [list[i], list[j]] = [list[j], list[i]];
    update(m.id, { suppliers: list });
  };

  const addSupplier = (m: PlanMaterial) => {
    const s = adding[m.id];
    if (!s?.name?.trim() || !s?.phone?.trim()) { setError("Enter a supplier name and phone number."); return; }
    update(m.id, { suppliers: [...m.suppliers, { name: s.name.trim(), phone: s.phone.trim(), previous_orders: 0 }] });
    setAdding({ ...adding, [m.id]: { name: "", phone: "" } });
    setError("");
  };

  async function approve() {
    const empty = materials!.filter((m) => !m.suppliers.some((s) => s.phone));
    if (empty.length) { setError(`Add at least one supplier with a phone number for: ${empty.map((m) => m.name).join(", ")}`); return; }
    setBusy(true); setError("");
    try {
      await api.editPlan(orderId, buyer, materials!.map((m) => ({
        material_id: m.id, spec: m.spec ?? undefined, suppliers: m.suppliers,
      })));
      await api.approve(orderId, buyer);
      onApproved();
    } catch (e) { setError(String(e)); setBusy(false); }
  }

  return (
    <div>
      <div className="card alert" style={{ marginTop: 16 }}>
        <strong>Check before anyone is called.</strong>{" "}
        Review each material&apos;s spec and supplier list. Edit, remove or reorder suppliers (top is called first), then approve.
      </div>
      {materials.map((m) => (
        <div className="card" key={m.id} style={{ marginTop: 16 }}>
          <h2 style={{ marginTop: 0 }}>{m.name} <span className="muted">{m.qty} {m.unit}, needed by {m.needed_by}</span></h2>
          {m.search_brief && <p className="muted">Agent brief: {m.search_brief}</p>}
          <label>Spec the supplier must confirm</label>
          <textarea rows={2} value={m.spec ?? ""} onChange={(e) => update(m.id, { spec: e.target.value })} />
          <table style={{ marginTop: 12 }}>
            <thead><tr><th>#</th><th>Supplier</th><th>Phone</th><th>Source</th><th></th></tr></thead>
            <tbody>
              {m.suppliers.map((s, i) => (
                <tr key={`${s.name}-${i}`}>
                  <td>{i + 1}</td>
                  <td>{s.name}{" "}
                    {s.previous_orders ? <span className="badge good">ordered {s.previous_orders}x before</span> : null}
                    {s.evidence && <div className="muted">{s.evidence}</div>}
                    {s.location && <div className="muted">{s.location}</div>}</td>
                  <td>{s.phone || <span className="badge warn">no number</span>}
                  <div className="muted">{s.verification_status?.replace("_", " ") || "manual"}</div></td>
                  <td>{s.product_url?.startsWith("https://") && <a href={s.product_url} target="_blank" rel="noreferrer">Product · </a>}
                  {s.source_url?.startsWith("https://") ? <a href={s.source_url} target="_blank" rel="noreferrer">link</a> : "–"}</td>
                  <td className="row" style={{ flexWrap: "nowrap" }}>
                    <button className="ghost" aria-label="Move up" onClick={() => move(m, i, -1)} disabled={i === 0}>↑</button>
                    <button className="ghost" aria-label="Move down" onClick={() => move(m, i, 1)} disabled={i === m.suppliers.length - 1}>↓</button>
                    <button className="ghost" aria-label="Remove" onClick={() => update(m.id, { suppliers: m.suppliers.filter((_, k) => k !== i) })}>✕</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="row" style={{ marginTop: 10 }}>
            <input style={{ flex: 2 }} placeholder="Add supplier name" value={adding[m.id]?.name ?? ""}
              onChange={(e) => setAdding({ ...adding, [m.id]: { ...(adding[m.id] ?? { phone: "" }), name: e.target.value } })} />
            <input style={{ flex: 1 }} placeholder="Phone (+43…)" value={adding[m.id]?.phone ?? ""}
              onChange={(e) => setAdding({ ...adding, [m.id]: { ...(adding[m.id] ?? { name: "" }), phone: e.target.value } })} />
            <button className="ghost" onClick={() => addSupplier(m)}>Add</button>
          </div>
        </div>
      ))}
      <div className="row" style={{ marginTop: 20 }}>
        <button disabled={busy} onClick={approve}>{busy ? "Calling suppliers…" : "Approve and start calls"}</button>
      </div>
      {error && <p className="error">{error}</p>}
    </div>
  );
}
