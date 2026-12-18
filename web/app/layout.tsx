import "./globals.css";
import { Access } from "@/components/Access";
import Link from "next/link";
import type { ReactNode } from "react";

export const metadata = {
  title: "Order Agent",
  description: "Grok plans, Mazed calls suppliers, buyers compare quotes.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header className="top">
          <Link href="/" className="brand">Order Agent</Link>
          <nav>
            <Link href="/">Orders</Link>
            <Link href="/suppliers">Suppliers</Link>
            <Link href="/team">Team</Link>
            <Link href="/shipping">Club orders</Link>
          </nav>
        </header>
        <main><Access>{children}</Access></main>
      </body>
    </html>
  );
}
