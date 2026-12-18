import "./globals.css";
import Link from "next/link";
import type { ReactNode } from "react";

export const metadata = {
  title: "Order Agent",
  description: "Grok plans, Mazed calls suppliers, Avalanche holds the payment.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header className="top">
          <Link href="/" className="brand">Order Agent</Link>
          <nav>
            <Link href="/">Orders</Link>
            <Link href="/team">Team</Link>
          </nav>
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
