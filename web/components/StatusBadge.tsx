export function StatusBadge({ status }: { status: string }) {
  const cls = status === "paid" || status === "delivered" ? "good"
    : status === "awaiting_pick" || status === "awaiting_approval" || status === "failed" ? "warn" : "";
  return <span className={`badge ${cls}`}>{status.replace("_", " ")}</span>;
}
