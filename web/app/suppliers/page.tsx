"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";

export default function Suppliers() {
  const [rows, setRows] = useState<Awaited<ReturnType<typeof api.suppliers>>>();
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  useEffect(() => { api.suppliers().then(setRows).catch(e => setError(String(e))); }, []);
  const filtered = rows?.filter(s => [s.name, s.location, ...s.materials].join(" ")
    .toLowerCase().includes(search.trim().toLowerCase()));
  return <section className="card">
    <h1>Supplier directory</h1>
    <p className="muted">A phone match means the number appeared on the linked page. Confirm specifications and availability before ordering.</p>
    <label htmlFor="search">Search by supplier, material or location</label>
    <input id="search" value={search} onChange={e => setSearch(e.target.value)} />
    {error ? <p className="error">{error}</p> : !filtered ? <p>Loading…</p> :
      !filtered.length ? <p>{rows?.length ? "No matches." : "Suppliers appear here after the first material search."}</p> :
      <table style={{marginTop: 16}}><thead><tr><th>Supplier</th><th>Materials</th><th>Phone</th><th>Checked</th></tr></thead>
      <tbody>{filtered.map(s => <tr key={s.id}>
        <td><strong>{s.name}</strong><div className="muted">{s.location}</div></td>
        <td>{s.materials.join(", ")}</td>
        <td>{s.phone}<div><span className={s.verification_status === "phone_matched" ? "badge good" : "badge warn"}>
          {s.verification_status?.replace("_", " ")}</span></div></td>
        <td>{s.checked_at.slice(0,10)}<div>{s.source_url?.startsWith("https://") &&
          <a href={s.source_url} target="_blank" rel="noreferrer">Contact page</a>}</div></td>
      </tr>)}</tbody></table>}
  </section>;
}
