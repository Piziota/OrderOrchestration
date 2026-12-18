"use client";
// Team view (Imploa requirement): who works on what, overlap alerts,
// shared notes and the live activity feed of humans and agents.
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Activity, Buyer, Note, Overlap } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

export default function TeamPage() {
  const [board, setBoard] = useState<Buyer[]>([]);
  const [overlaps, setOverlaps] = useState<Overlap[]>([]);
  const [notes, setNotes] = useState<Note[]>([]);
  const [feed, setFeed] = useState<Activity[]>([]);
  const [note, setNote] = useState({ author: "buyer-a", supplier: "", body: "" });
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [b, o, n, a] = await Promise.all([api.board(), api.overlaps(), api.notes(), api.activity()]);
      setBoard(b); setOverlaps(o); setNotes(n); setFeed(a);
    } catch (e) { setError(String(e)); }
  }, []);

  useEffect(() => {
    load();
    const t = setInterval(load, 3000); // TODO(web-stream): switch to Supabase realtime
    return () => clearInterval(t);
  }, [load]);

  async function addNote(e: React.FormEvent) {
    e.preventDefault();
    if (!note.body.trim()) { setError("Write a note first."); return; }
    await api.addNote({ author: note.author, body: note.body, supplier: note.supplier || undefined });
    setNote({ ...note, body: "" }); setError(""); load();
  }

  return (
    <div>
      <h1>Team board</h1>
      <div className="grid cols-4">
        {board.map((b) => (
          <div className="card" key={b.id}>
            <strong>{b.name}</strong>
            {b.orders.length === 0 && <p className="muted">No orders</p>}
            {b.orders.map((o) => (
              <div key={o.id} style={{ marginTop: 10 }}>
                <Link href={`/orders/${o.id}`}>{o.customer}</Link> <StatusBadge status={o.status} />
              </div>
            ))}
          </div>
        ))}
      </div>

      <h2>Overlap alerts</h2>
      {overlaps.length === 0 && <p className="muted">No shared materials across open orders.</p>}
      <div className="grid cols-2">
        {overlaps.map((o) => (
          <div className="card alert" key={o.id}>
            <strong>{o.canonical_name}</strong>: {o.total_qty} {o.unit} across {o.order_ids.length} orders
            <p className="muted">Buyers: {o.buyer_ids.join(", ")}</p>
            {o.combined ? <span className="badge good">combined</span>
              : <button className="ghost" onClick={async () => { await api.combine(o.id, "buyer-a"); load(); }}>Combine into one order</button>}
          </div>
        ))}
      </div>

      <div className="grid cols-2" style={{ marginTop: 8 }}>
        <div>
          <h2>Shared notes</h2>
          <form className="card" onSubmit={addNote}>
            <label>Supplier (optional)</label>
            <input value={note.supplier} onChange={(e) => setNote({ ...note, supplier: e.target.value })} />
            <label>Note</label>
            <textarea rows={2} value={note.body} onChange={(e) => { setNote({ ...note, body: e.target.value }); setError(""); }} />
            <div style={{ marginTop: 10 }}><button>Add note</button></div>
            {error && <p className="error">{error}</p>}
          </form>
          <ul className="feed">
            {notes.map((n) => <li key={n.id}><strong>{n.supplier ?? "General"}</strong>: {n.body} <span className="muted">({n.author})</span></li>)}
          </ul>
        </div>
        <div>
          <h2>Activity</h2>
          <ul className="feed card">
            {feed.map((a) => (
              <li key={a.id}>
                <span className={`badge ${a.actor_type === "human" ? "good" : ""}`}>{a.actor_type}</span>{" "}
                <strong>{a.actor}</strong>: {a.action}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
