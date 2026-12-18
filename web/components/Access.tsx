"use client";
import { useState, useEffect, type ReactNode } from "react";
import { api } from "@/lib/api";

export function Access({ children }: { children: ReactNode }) {
  const [buyer, setBuyer] = useState("");
  const [error, setError] = useState("");
  async function check() {
    try {
      const me = await api.me();
      sessionStorage.setItem("buyerId", me.buyer_id);
      setBuyer(me.buyer_id);
    } catch {
      setError("Check your buyer token and API connection.");
    }
  }
  useEffect(() => { if (sessionStorage.getItem("buyerToken")) void check(); }, []);
  if (buyer) return <>
    <div className="row">{buyer}
      <button className="ghost" onClick={() => {
        sessionStorage.removeItem("buyerToken");
        sessionStorage.removeItem("buyerId");
        setBuyer("");
      }}>Sign out</button>
    </div>{children}
  </>;
  return <form className="card" onSubmit={e => {
    e.preventDefault();
    sessionStorage.setItem("buyerToken", String(new FormData(e.currentTarget).get("token")).trim());
    void check();
  }}>
    <h1>Buyer sign-in</h1>
    <label htmlFor="token">Buyer token</label>
    <input id="token" name="token" type="password" required autoComplete="current-password" />
    <button style={{ marginTop: 16 }}>Sign in</button>
    {error && <p className="error">{error}</p>}
  </form>;
}
