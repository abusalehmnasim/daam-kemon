import { StoreBadge } from "@/components/StoreBadge";

const STORES = [
  {
    name: "shwapno",
    displayName: "Shwapno",
    fee: "৳70",
    freeThreshold: "৳2,000+",
    speed: "Same Day Slot",
    note: "Bangladesh's largest retail chain with store pickup.",
  },
  {
    name: "unimart",
    displayName: "Unimart",
    fee: "৳80",
    freeThreshold: "None",
    speed: "Scheduled Slot",
    note: "Wide imported & everyday selection across Dhaka.",
  },
  {
    name: "agora",
    displayName: "Agora",
    fee: "৳70 (est.)",
    freeThreshold: "None",
    speed: "Scheduled Slot",
    note: "Established supermarket chain with daily groceries.",
  },
  {
    name: "daraz",
    displayName: "Daraz Mart",
    fee: "৳60 (est.)",
    freeThreshold: "Offers vary",
    speed: "Next Day",
    note: "Nationwide marketplace logistics covering 64 districts.",
  },
  {
    name: "othoba",
    displayName: "Othoba",
    fee: "৳80",
    freeThreshold: "None",
    speed: "Standard Slot",
    note: "PRAN-RFL official e-commerce with direct brand stock.",
  },
];

export function StoreMatrix() {
  return (
    <section className="rounded-2xl border border-line bg-card p-5 shadow-soft sm:p-7">
      <div className="flex flex-col justify-between gap-2 border-b border-line pb-4 sm:flex-row sm:items-end">
        <div>
          <h2 className="font-display text-lg font-bold tracking-tight text-ink sm:text-xl">
            Tracked Supermarkets &amp; Delivery Fees
          </h2>
          <p className="mt-0.5 text-xs text-muted sm:text-sm">
            Delivery tiers factored directly into the Basket Optimizer.
          </p>
        </div>
        <span className="text-xs font-medium text-muted">Daily sync at 01:00 UTC</span>
      </div>

      <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {STORES.map((st) => (
          <div
            key={st.name}
            className="flex flex-col justify-between rounded-xl border border-line bg-paper/50 p-4"
          >
            <div>
              <StoreBadge storeName={st.name} displayName={st.displayName} size="sm" />
              <div className="mt-3 flex items-baseline justify-between border-b border-line pb-2 text-xs">
                <span className="text-muted">Delivery</span>
                <span className="tnum font-bold text-ink">{st.fee}</span>
              </div>
              <div className="mt-2 flex items-baseline justify-between text-xs">
                <span className="text-muted">Free from</span>
                <span className="tnum font-semibold text-ink">{st.freeThreshold}</span>
              </div>
            </div>
            <p className="mt-3 text-[11px] leading-relaxed text-muted">{st.speed}</p>
          </div>
        ))}
      </div>
    </section>
  );
}
