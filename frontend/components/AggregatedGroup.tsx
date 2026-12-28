"use client";

import { ProductPhoto } from "@/components/ProductPhoto";
import { StoreBadge } from "@/components/StoreBadge";
import { api } from "@/lib/api";
import { add as addToBasket } from "@/lib/basketStore";
import { collectOfferingImageUrls, collectSingleOfferingUrls } from "@/lib/productImages";
import { productSlug } from "@/lib/slug";
import type { AggregatedGroup, AggregatedOffering } from "@/types";
import Link from "next/link";
import { useMemo, useState } from "react";

function taka(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return "৳" + Math.round(n).toLocaleString("en-US");
}

function unitBasis(group: AggregatedGroup): { divisor: number; label: string } | null {
  const v = group.size_value;
  if (!v || v <= 0 || !group.size_unit) return null;
  const u = group.size_unit.toUpperCase();
  if (u === "L") return { divisor: v, label: "/L" };
  if (u === "ML") return { divisor: v / 1000, label: "/L" };
  if (u === "KG") return { divisor: v, label: "/kg" };
  if (u === "G") return { divisor: v / 1000, label: "/kg" };
  if (u === "PCS") return { divisor: v, label: group.category === "eggs" ? "/egg" : "/pc" };
  return null;
}

function unitPrice(price: number, basis: { divisor: number; label: string }): string {
  const val = price / basis.divisor;
  const rounded = val >= 100 ? Math.round(val) : Math.round(val * 10) / 10;
  return "৳" + rounded.toLocaleString("en-US") + basis.label;
}

function ConfidenceTag({ confidence }: { confidence: number | null }) {
  if (confidence == null || confidence >= 0.99) return null;
  const label = confidence >= 0.85 ? "brand match" : confidence >= 0.7 ? "category" : "approx";
  return (
    <span
      className="rounded bg-paper px-1.5 py-0.5 text-[10px] font-medium text-muted"
      title="Match confidence"
    >
      {label}
    </span>
  );
}

export function AggregatedGroupCard({ group }: { group: AggregatedGroup }) {
  const [addedKey, setAddedKey] = useState<string | null>(null);
  const basis = useMemo(() => unitBasis(group), [group]);

  const rows = useMemo(() => {
    return [...group.offerings].sort(
      (a, b) => Number(!a.in_stock) - Number(!b.in_stock) || a.price - b.price
    );
  }, [group.offerings]);

  const storeCount = useMemo(
    () => new Set(group.offerings.map((o) => o.store_name)).size,
    [group.offerings]
  );

  const inStockOfferings = useMemo(() => rows.filter((r) => r.in_stock), [rows]);
  const highestPrice = useMemo(
    () => (inStockOfferings.length > 0 ? Math.max(...inStockOfferings.map((r) => r.price)) : 0),
    [inStockOfferings]
  );

  const maxSavings = useMemo(() => {
    if (!group.cheapest_price || highestPrice <= group.cheapest_price) return 0;
    return highestPrice - group.cheapest_price;
  }, [group.cheapest_price, highestPrice]);

  const headerPhotos = useMemo(
    () => collectOfferingImageUrls(rows, group.category),
    [rows, group.category]
  );

  const handleAdd = (off: AggregatedOffering, imageUrl?: string) => {
    addToBasket({
      query: group.display_name,
      label: `${off.brand ? off.brand + " · " : ""}${group.display_name}`,
      quantity: 1,
      imageUrl,
    });
    setAddedKey(`${off.store_product_id}`);
    setTimeout(() => setAddedKey(null), 1400);
  };

  return (
    <article className="product-card-container overflow-hidden rounded-2xl border border-line bg-card shadow-soft">
      <header className="flex items-center gap-3.5 border-b border-line bg-paper/60 px-4 py-3.5 sm:gap-4 sm:px-5 sm:py-4">
        <ProductPhoto
          urls={headerPhotos}
          alt={group.display_name}
          width={72}
          height={72}
          className="h-16 w-16 rounded-xl p-1.5 sm:h-[72px] sm:w-[72px]"
          fallbackLabel={group.display_name}
        />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-display text-base font-bold leading-snug text-ink sm:text-lg">
              {group.display_name}
            </h2>
            {maxSavings >= 10 && (
              <span className="inline-flex items-center rounded-full bg-save px-2 py-0.5 text-[11px] font-bold text-white">
                ৳{Math.round(maxSavings)} পর্যন্ত সাশ্রয়
              </span>
            )}
          </div>
          <p className="mt-0.5 text-xs text-muted">
            {group.offerings.length} {group.offerings.length === 1 ? "offer" : "offers"} across{" "}
            {storeCount} {storeCount === 1 ? "store" : "stores"}
          </p>
        </div>
        {group.cheapest_price != null && (
          <div className="shrink-0 text-right">
            <div className="text-[10px] font-bold uppercase tracking-wider text-save-dark">
              Cheapest
            </div>
            <div className="tnum text-xl font-extrabold leading-tight text-ink sm:text-2xl">
              {taka(group.cheapest_price)}
            </div>
            {basis && (
              <div className="tnum text-[11px] font-medium text-muted">
                {unitPrice(group.cheapest_price, basis)}
              </div>
            )}
          </div>
        )}
      </header>

      <ul className="divide-y divide-line">
        {rows.map((o) => {
          const isCheapest = o.in_stock && o.price === group.cheapest_price;
          const savingsVsHighest =
            highestPrice > o.price && isCheapest ? highestPrice - o.price : 0;
          const rowPhotos = collectSingleOfferingUrls(o, rows, group.category);

          return (
            <li
              key={o.store_product_id}
              className={`px-4 py-3.5 text-sm transition-colors sm:px-5 ${
                isCheapest ? "border-l-[3px] border-save bg-save-weak/40" : "hover:bg-paper/40"
              } ${o.in_stock ? "" : "opacity-60"}`}
            >
              <div className="flex items-start gap-3">
                <ProductPhoto
                  urls={rowPhotos}
                  alt={o.store_product_name}
                  width={48}
                  height={48}
                  className="h-12 w-12 rounded-lg p-1"
                  fallbackLabel={o.brand || o.store_product_name}
                />

                <div className="min-w-0 flex-1">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <StoreBadge
                          storeName={o.store_name}
                          displayName={o.store_display_name}
                          size="sm"
                        />
                        {isCheapest && (
                          <span className="shrink-0 rounded-full bg-save px-2 py-0.5 text-[10px] font-bold text-white">
                            Lowest
                          </span>
                        )}
                        {savingsVsHighest >= 10 && (
                          <span className="hidden shrink-0 text-xs font-semibold text-save-dark sm:inline-block">
                            (৳{Math.round(savingsVsHighest)} সাশ্রয়)
                          </span>
                        )}
                        {o.is_sponsored && (
                          <span className="shrink-0 rounded bg-paper px-1.5 py-px text-[10px] text-faint">
                            ad
                          </span>
                        )}
                        <ConfidenceTag confidence={o.match_confidence} />
                      </div>

                      <div className="mt-1 flex min-w-0 flex-wrap items-center gap-x-1.5 text-xs text-muted">
                        {o.brand && (
                          <span className="shrink-0 font-semibold capitalize text-ink">
                            {o.brand}
                          </span>
                        )}
                        {o.product_id != null ? (
                          <Link
                            href={`/product/${productSlug({ id: o.product_id, name: o.product_name })}`}
                            className="truncate underline-offset-2 hover:text-brand hover:underline"
                            title={`See all prices for ${o.product_name}`}
                          >
                            {o.store_product_name}
                          </Link>
                        ) : (
                          <span className="truncate">{o.store_product_name}</span>
                        )}
                      </div>
                    </div>

                    <div className="shrink-0 text-right">
                      {o.in_stock ? (
                        <>
                          <div
                            className={`tnum text-base font-extrabold leading-tight ${
                              isCheapest ? "text-save-dark" : "text-ink"
                            }`}
                          >
                            {taka(o.price)}
                          </div>
                          {o.original_price && o.original_price > o.price ? (
                            <div className="tnum text-xs text-faint line-through">
                              {taka(o.original_price)}
                            </div>
                          ) : null}
                          {basis && (
                            <div className="tnum text-[11px] text-muted">
                              {unitPrice(o.price, basis)}
                            </div>
                          )}
                        </>
                      ) : (
                        <span className="text-xs font-medium text-faint">Out of stock</span>
                      )}
                    </div>
                  </div>

                  <div className="mt-2.5 flex flex-wrap items-center justify-end gap-2">
                    {o.product_id != null && (
                      <Link
                        href={`/product/${productSlug({ id: o.product_id, name: o.product_name })}`}
                        className="inline-flex h-8 items-center rounded-lg border border-line bg-card px-2.5 text-xs font-semibold text-ink transition-colors hover:border-line-strong"
                      >
                        Compare
                      </Link>
                    )}
                    {o.in_stock && (
                      <button
                        type="button"
                        onClick={() => handleAdd(o, rowPhotos[0])}
                        className={`h-8 rounded-lg px-3 text-xs font-bold text-white transition-colors ${
                          addedKey === `${o.store_product_id}`
                            ? "bg-save"
                            : "bg-brand hover:bg-brand-dark"
                        }`}
                      >
                        {addedKey === `${o.store_product_id}` ? "Added ✓" : "+ Basket"}
                      </button>
                    )}
                    <a
                      href={api.clickUrl(o.store_product_id)}
                      target="_blank"
                      rel="noopener noreferrer sponsored"
                      className="inline-flex h-8 items-center gap-1 rounded-lg border border-line bg-card px-2.5 text-xs font-semibold text-muted transition-colors hover:border-line-strong hover:text-ink"
                    >
                      <span>Visit</span>
                      <span aria-hidden="true">↗</span>
                    </a>
                  </div>
                </div>
              </div>
            </li>
          );
        })}
      </ul>
    </article>
  );
}
