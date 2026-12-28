"use client";

import { ProductPhoto } from "@/components/ProductPhoto";
import { StoreBadge } from "@/components/StoreBadge";
import { api } from "@/lib/api";
import {
  add as addToBasket,
  load,
  remove,
  setQuantity,
  toApi,
  type BasketEntry,
} from "@/lib/basketStore";
import {
  CATEGORY_FALLBACK_PHOTOS,
  inferCategoryFromQuery,
  isRealProductImageUrl,
} from "@/lib/productImages";
import type { BasketOptimizeResponse, StorePlanOut } from "@/types";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

function fmt(n: number) {
  return "৳" + Math.round(n).toLocaleString("en-US");
}

const QUICK_ADDS = [
  { label: "5L Soybean Oil", q: "5L soybean oil", cat: "cooking_oil" },
  { label: "Miniket Rice 5kg", q: "miniket rice 5kg", cat: "rice" },
  { label: "Sugar 1kg", q: "sugar 1kg", cat: "sugar" },
  { label: "12 Eggs", q: "12 eggs", cat: "eggs" },
  { label: "Masoor Dal 1kg", q: "masoor dal 1kg", cat: "lentils" },
];

function entryPhotos(e: BasketEntry): string[] {
  const cat = inferCategoryFromQuery(e.query || e.label);
  const fallbacks = cat ? (CATEGORY_FALLBACK_PHOTOS[cat] ?? []) : [];
  if (isRealProductImageUrl(e.imageUrl)) {
    return [e.imageUrl, ...fallbacks.filter((u) => u !== e.imageUrl)];
  }
  return fallbacks;
}

function QtyInput({ value, onCommit }: { value: number; onCommit: (n: number) => void }) {
  const [text, setText] = useState(String(value));
  useEffect(() => {
    setText(String(value));
  }, [value]);
  const commit = () => {
    const n = Math.max(1, Math.min(1000, Math.floor(Number(text) || 1)));
    setText(String(n));
    onCommit(n);
  };
  return (
    <div className="flex items-center rounded-xl border border-line bg-paper p-0.5">
      <button
        type="button"
        onClick={() => {
          const n = Math.max(1, value - 1);
          setText(String(n));
          onCommit(n);
        }}
        aria-label="Decrease quantity"
        className="flex h-8 w-8 items-center justify-center rounded-lg text-sm font-bold text-ink hover:bg-line/60"
      >
        −
      </button>
      <input
        type="number"
        min={1}
        max={1000}
        value={text}
        onChange={(ev) => setText(ev.target.value)}
        onBlur={commit}
        onKeyDown={(ev) => {
          if (ev.key === "Enter") ev.currentTarget.blur();
        }}
        aria-label="Quantity"
        className="tnum w-10 bg-transparent text-center text-xs font-bold text-ink focus:outline-none"
      />
      <button
        type="button"
        onClick={() => {
          const n = Math.min(1000, value + 1);
          setText(String(n));
          onCommit(n);
        }}
        aria-label="Increase quantity"
        className="flex h-8 w-8 items-center justify-center rounded-lg text-sm font-bold text-ink hover:bg-line/60"
      >
        +
      </button>
    </div>
  );
}

function PlanCard({ plan, best }: { plan: StorePlanOut; best?: boolean }) {
  return (
    <article
      className={`rounded-2xl border bg-card p-5 shadow-soft ${
        best ? "border-save ring-1 ring-save/25" : "border-line"
      }`}
    >
      <header className="mb-4 flex items-start justify-between gap-3 border-b border-line pb-3.5">
        <div className="flex flex-wrap items-center gap-2">
          <StoreBadge storeName={plan.store} displayName={plan.store_display_name} size="md" />
          {best && (
            <span className="rounded-full bg-save px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white">
              Cheapest Single Store
            </span>
          )}
        </div>
        <div className="text-right">
          <div className="text-[10px] font-bold uppercase tracking-wider text-muted">
            Total Cost
          </div>
          <div className="tnum text-2xl font-extrabold leading-tight text-ink">
            {fmt(plan.total)}
          </div>
        </div>
      </header>

      <ul className="divide-y divide-line text-sm">
        {plan.items.map((it) => (
          <li key={it.item_key} className="flex justify-between gap-3 py-2">
            <span className="truncate text-ink">
              {it.label} <span className="text-xs font-medium text-muted">× {it.quantity}</span>
            </span>
            <span className="tnum shrink-0 font-semibold text-ink">{fmt(it.line_total)}</span>
          </li>
        ))}
      </ul>

      <div className="mt-4 flex justify-between rounded-xl bg-paper px-3 py-2 text-xs font-semibold text-muted">
        <span className="tnum">Items: {fmt(plan.items_subtotal)}</span>
        <span className="tnum">
          Delivery: {plan.delivery_fee === 0 ? "FREE" : fmt(plan.delivery_fee)}
        </span>
      </div>

      {plan.missing_items.length > 0 && (
        <p className="mt-3 text-xs font-medium text-warn">
          {plan.missing_items.length} {plan.missing_items.length === 1 ? "item" : "items"} not
          available at this store
        </p>
      )}
    </article>
  );
}

export default function BasketPage() {
  const [entries, setEntries] = useState<BasketEntry[]>([]);
  const [result, setResult] = useState<BasketOptimizeResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setEntries(load());
  }, []);

  const optimizeSeq = useRef(0);

  const refreshOptimize = async (next: BasketEntry[]) => {
    if (next.length === 0) {
      setResult(null);
      return;
    }
    const seq = ++optimizeSeq.current;
    setLoading(true);
    setError(null);
    try {
      const res = await api.optimize(toApi(next));
      if (seq === optimizeSeq.current) setResult(res);
    } catch (e) {
      if (seq === optimizeSeq.current) setError(String(e));
    } finally {
      if (seq === optimizeSeq.current) setLoading(false);
    }
  };

  useEffect(() => {
    void refreshOptimize(entries);
  }, [entries]);

  if (entries.length === 0) {
    return (
      <div className="mx-auto max-w-lg rounded-2xl border border-line bg-card px-6 py-14 text-center shadow-soft">
        <h1 className="font-display text-3xl font-bold tracking-tight text-ink">
          Your basket is empty
        </h1>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          Add grocery items to compare the cheapest single supermarket versus an optimal split order
          after delivery fees.
        </p>

        <div className="mt-6 flex flex-wrap justify-center gap-2">
          {QUICK_ADDS.map((s) => (
            <button
              key={s.q}
              type="button"
              onClick={() => {
                const updated = addToBasket({
                  query: s.q,
                  label: s.label,
                  quantity: 1,
                  imageUrl: CATEGORY_FALLBACK_PHOTOS[s.cat]?.[0],
                });
                setEntries(updated);
              }}
              className="rounded-full border border-line bg-paper px-3.5 py-1.5 text-xs font-semibold text-ink transition-colors hover:border-line-strong hover:bg-card"
            >
              + {s.label}
            </button>
          ))}
        </div>

        <div className="mt-7">
          <Link
            href="/"
            className="inline-flex items-center rounded-xl bg-brand px-6 py-3 text-xs font-bold text-white transition-colors hover:bg-brand-dark"
          >
            Browse Today&apos;s Prices →
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
        <div>
          <h1 className="font-display text-3xl font-bold tracking-tight text-ink">
            Basket Optimizer
          </h1>
          <p className="mt-1 text-sm text-muted">
            {entries.length} {entries.length === 1 ? "item" : "items"} in your shopping list. We
            compute the cheapest single store and optimal split.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            if (confirm("Clear all items from your basket?")) {
              for (const e of entries) remove(e.id);
              setEntries([]);
            }
          }}
          className="self-start text-xs font-semibold text-error hover:underline sm:self-auto"
        >
          Clear entire basket
        </button>
      </div>

      {/* Item list */}
      <div className="overflow-hidden rounded-2xl border border-line bg-card shadow-soft">
        <div className="border-b border-line bg-paper/60 px-5 py-3 text-xs font-bold uppercase tracking-wider text-muted">
          Items in Comparison
        </div>
        <ul className="divide-y divide-line">
          {entries.map((e) => (
            <li key={e.id} className="flex items-center justify-between gap-3 p-4 sm:px-5">
              <div className="flex min-w-0 flex-1 items-center gap-3">
                <ProductPhoto
                  urls={entryPhotos(e)}
                  alt={e.label}
                  width={48}
                  height={48}
                  className="h-12 w-12 rounded-lg p-1"
                  fallbackLabel={e.label}
                />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-display text-sm font-bold text-ink sm:text-base">
                    {e.label}
                  </p>
                  {e.query && <p className="truncate text-xs text-muted">Matched to: {e.query}</p>}
                </div>
              </div>
              <div className="flex shrink-0 items-center gap-2 sm:gap-3">
                <QtyInput value={e.quantity} onCommit={(n) => setEntries(setQuantity(e.id, n))} />
                <button
                  type="button"
                  onClick={() => setEntries(remove(e.id))}
                  className="flex h-8 w-8 items-center justify-center rounded-lg text-muted hover:bg-error-weak hover:text-error"
                  aria-label={`Remove ${e.label}`}
                >
                  <svg
                    className="h-4 w-4"
                    fill="none"
                    viewBox="0 0 24 24"
                    strokeWidth={2}
                    stroke="currentColor"
                    aria-hidden="true"
                  >
                    <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                  </svg>
                </button>
              </div>
            </li>
          ))}
        </ul>
      </div>

      {loading && (
        <p className="rounded-xl border border-line bg-card p-4 text-xs font-medium text-muted">
          Calculating optimal store combination across active supermarkets…
        </p>
      )}

      {error && (
        <div className="rounded-xl border border-error/30 bg-error-weak p-4 text-xs text-error">
          Couldn&apos;t optimize the basket right now. Please retry in a few moments.
        </div>
      )}

      {result?.unresolved_items && result.unresolved_items.length > 0 && (
        <div className="rounded-xl border border-line bg-paper p-4 text-xs text-muted">
          Could not find equivalent listings for:{" "}
          <strong className="text-ink">{result.unresolved_items.join(", ")}</strong>
        </div>
      )}

      {/* Optimal split */}
      {result && result.split.length > 0 && (
        <section className="space-y-4">
          <div className="rounded-2xl border border-save/30 bg-save-weak p-5">
            <span className="inline-flex items-center rounded-full bg-save px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wider text-white">
              Smart Split Recommendation
            </span>
            <h2 className="mt-2.5 font-display text-2xl font-bold tracking-tight text-ink">
              Save <span className="tnum text-save-dark">{fmt(result.split_savings)}</span> by
              splitting between {result.split.length} stores
            </h2>
            <p className="mt-1 text-xs text-muted sm:text-sm">
              Even after paying separate delivery fees, this split is cheaper than any single
              supermarket.
            </p>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            {result.split.map((p) => (
              <PlanCard key={p.store} plan={p} />
            ))}
          </div>
        </section>
      )}

      {/* Cheapest single store */}
      {result?.single_store && (
        <section className="space-y-3">
          <h2 className="text-xs font-bold uppercase tracking-wider text-muted">
            Single Store Option (One Delivery)
          </h2>
          <PlanCard plan={result.single_store} best={result.split.length === 0} />
        </section>
      )}

      {/* All stores ranked */}
      {result && result.all_single_store.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-xs font-bold uppercase tracking-wider text-muted">
            All Supermarkets Ranked (Single Store)
          </h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {result.all_single_store.map((p) => (
              <PlanCard key={p.store} plan={p} />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
