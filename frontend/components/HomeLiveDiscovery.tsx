"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ProductPhoto } from "@/components/ProductPhoto";
import { SearchBar } from "@/components/SearchBar";
import { StoreBadge } from "@/components/StoreBadge";
import { api } from "@/lib/api";
import { add as addToBasket } from "@/lib/basketStore";
import {
  CATEGORY_FALLBACK_PHOTOS,
  collectOfferingImageUrls,
  isRealProductImageUrl,
} from "@/lib/productImages";
import type { HomeStapleItem } from "@/lib/server-api";
import { productSlug } from "@/lib/slug";
import type { AggregatedGroup } from "@/types";

const QUICK_SEARCHES = [
  { label: "5L Soybean Oil", q: "5L soybean oil" },
  { label: "Miniket Rice 5kg", q: "miniket rice 5kg" },
  { label: "12 Eggs", q: "12 eggs" },
  { label: "Masoor Dal 1kg", q: "masoor dal 1kg" },
  { label: "Atta 2kg", q: "atta 2kg" },
  { label: "Sugar 1kg", q: "sugar 1kg" },
  { label: "Tea 400g", q: "tea 400g" },
  { label: "Detergent 1kg", q: "detergent 1kg" },
];

const HOME_STAPLE_SPECS: Array<{
  query: string;
  label: string;
  category: string;
  preferredSub?: string;
}> = [
  {
    query: "5L soybean oil",
    label: "5L Soybean Oil",
    category: "cooking_oil",
    preferredSub: "soybean",
  },
  {
    query: "miniket rice 5kg",
    label: "Miniket Rice 5kg",
    category: "rice",
    preferredSub: "miniket",
  },
  { query: "12 eggs", label: "12 Eggs Pack", category: "eggs" },
  { query: "powdered milk 500g", label: "Milk Powder 500g", category: "powdered_milk" },
  {
    query: "masoor dal 1kg",
    label: "Masoor Dal 1kg",
    category: "lentils",
    preferredSub: "masoor",
  },
  { query: "atta 2kg", label: "Atta 2kg", category: "flour", preferredSub: "atta" },
  { query: "sugar 1kg", label: "Sugar 1kg", category: "sugar" },
  { query: "tea 400g", label: "Black Tea 400g", category: "tea", preferredSub: "black" },
];

const CORE_CATEGORIES = [
  { key: "cooking_oil", name: "Cooking Oil", bnName: "ভোজ্য তেল" },
  { key: "rice", name: "Rice", bnName: "চাল" },
  { key: "eggs", name: "Eggs", bnName: "ডিম" },
  { key: "powdered_milk", name: "Powdered Milk", bnName: "গুঁড়া দুধ" },
  { key: "lentils", name: "Lentils (Dal)", bnName: "ডাল" },
  { key: "flour", name: "Flour & Atta", bnName: "আটা ও ময়দা" },
  { key: "spices", name: "Spices", bnName: "মসলা" },
  { key: "tea", name: "Tea", bnName: "চা" },
];

function taka(n: number): string {
  return "৳" + Math.round(n).toLocaleString("en-US");
}

function formatUnitRate(price: number, sizeValue: number | null, sizeUnit: string | null) {
  if (!sizeValue || sizeValue <= 0 || !sizeUnit) return null;
  const u = sizeUnit.toUpperCase();
  let divisor = 0;
  let label = "";
  if (u === "L") {
    divisor = sizeValue;
    label = "/L";
  } else if (u === "ML") {
    divisor = sizeValue / 1000;
    label = "/L";
  } else if (u === "KG") {
    divisor = sizeValue;
    label = "/kg";
  } else if (u === "G") {
    divisor = sizeValue / 1000;
    label = "/kg";
  } else if (u === "PCS") {
    divisor = sizeValue;
    label = "/pc";
  }
  if (!divisor) return null;
  const val = price / divisor;
  const rounded = val >= 100 ? Math.round(val) : Math.round(val * 10) / 10;
  return `৳${rounded.toLocaleString("en-US")}${label}`;
}

function selectClientStaple(
  spec: (typeof HOME_STAPLE_SPECS)[number],
  groups: AggregatedGroup[]
): HomeStapleItem | null {
  const ranked = groups
    .map((g) => {
      const offers = g.offerings.filter((o) => o.store_name !== "chaldal");
      const inStock = offers.filter((o) => o.in_stock).sort((a, b) => a.price - b.price);
      if (inStock.length === 0) return null;
      const storeCount = new Set(inStock.map((o) => o.store_name)).size;
      const hasRealPhoto = inStock.some((o) => isRealProductImageUrl(o.image_url));
      const subMatch = spec.preferredSub
        ? (g.subcategory || "").toLowerCase().includes(spec.preferredSub) ||
          g.display_name.toLowerCase().includes(spec.preferredSub)
        : false;
      const isNoise =
        spec.category === "eggs" &&
        /ceramic|seasoning|cruet|salt and pepper|combo/i.test(
          `${g.display_name} ${inStock[0].store_product_name}`
        );
      if (isNoise) return null;
      const score =
        (hasRealPhoto ? 100 : 0) +
        (subMatch ? 40 : 0) +
        (g.category === spec.category ? 20 : 0) +
        storeCount * 15 +
        Math.min(inStock.length, 10);
      return { g, offers, inStock, storeCount, score };
    })
    .filter((x): x is NonNullable<typeof x> => x !== null)
    .sort((a, b) => b.score - a.score);

  const best = ranked[0];
  if (!best) return null;
  const cheapest = best.inStock[0];
  const highestPrice = Math.max(...best.inStock.map((o) => o.price));
  return {
    query: spec.query,
    label: spec.label,
    category: best.g.category,
    displayName: best.g.display_name,
    sizeValue: best.g.size_value,
    sizeUnit: best.g.size_unit,
    cheapestPrice: cheapest.price,
    highestPrice,
    savings: highestPrice > cheapest.price ? highestPrice - cheapest.price : 0,
    cheapestStore: cheapest.store_name,
    cheapestStoreDisplayName: cheapest.store_display_name,
    cheapestBrand: cheapest.brand,
    storeCount: best.storeCount,
    offerCount: best.offers.length,
    productId: cheapest.product_id,
    productName: cheapest.product_name,
    imageUrls: collectOfferingImageUrls(best.offers, best.g.category),
  };
}

export function HomeLiveDiscovery({
  initialStaples,
  initialCategoryCounts,
}: {
  initialStaples: HomeStapleItem[];
  initialCategoryCounts: Record<string, number>;
}) {
  const [staples, setStaples] = useState<HomeStapleItem[]>(initialStaples);
  const [categoryCounts, setCategoryCounts] =
    useState<Record<string, number>>(initialCategoryCounts);
  const [loading, setLoading] = useState(initialStaples.length === 0);
  const [addedKey, setAddedKey] = useState<string | null>(null);

  useEffect(() => {
    if (initialStaples.length > 0) return;
    let active = true;
    setLoading(true);
    Promise.all([
      Promise.allSettled(HOME_STAPLE_SPECS.map((s) => api.search(s.query))),
      api.categories().catch(() => null),
    ])
      .then(([results, tree]) => {
        if (!active) return;
        const nextStaples: HomeStapleItem[] = [];
        results.forEach((res, idx) => {
          if (res.status === "fulfilled" && res.value.groups?.length) {
            const item = selectClientStaple(HOME_STAPLE_SPECS[idx], res.value.groups);
            if (item) nextStaples.push(item);
          }
        });
        setStaples(nextStaples);
        if (tree) {
          const counts: Record<string, number> = {};
          for (const g of tree) {
            for (const c of g.categories) counts[c.key] = c.listing_count;
          }
          setCategoryCounts(counts);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [initialStaples.length]);

  const handleAdd = (item: HomeStapleItem) => {
    addToBasket({
      query: item.displayName,
      label: item.displayName,
      quantity: 1,
      imageUrl: item.imageUrls[0],
    });
    setAddedKey(item.query);
    setTimeout(() => setAddedKey(null), 1400);
  };

  return (
    <div className="space-y-12 sm:space-y-14">
      {/* 1. Compact Daylight Search Hero */}
      <section className="rounded-2xl border border-line bg-card p-6 shadow-soft sm:p-10">
        <div className="mx-auto max-w-3xl text-center">
          <p className="text-xs font-semibold text-brand sm:text-sm">
            বাংলাদেশের ৫টি সুপারশপের প্রতিদিনের বাজার দর
          </p>
          <h1 className="mt-2 font-display text-3xl font-extrabold tracking-tight text-ink sm:text-5xl">
            সঠিক দামে নিত্যবাজার।
          </h1>
          <p className="mx-auto mt-2.5 max-w-xl text-sm text-muted sm:text-base">
            Compare live daily grocery prices across Shwapno, Unimart, Agora, Daraz &amp; Othoba —
            grouped by product type and pack size.
          </p>

          <div className="mt-6 text-left">
            <SearchBar autoFocus={false} />
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
            {QUICK_SEARCHES.map((s) => (
              <Link
                key={s.q}
                href={`/search?q=${encodeURIComponent(s.q)}`}
                className="rounded-full border border-line bg-paper px-3 py-1.5 text-xs font-semibold text-ink transition-colors hover:border-line-strong hover:bg-card"
              >
                {s.label}
              </Link>
            ))}
          </div>
        </div>
      </section>

      {/* 2. Live Essential Staples Shelf (Real Products + Real Photos) */}
      <section className="space-y-4">
        <div className="flex flex-col justify-between gap-2 sm:flex-row sm:items-end">
          <div>
            <h2 className="font-display text-xl font-bold tracking-tight text-ink sm:text-2xl">
              আজকের নিত্যপ্রয়োজনীয় বাজার দর
            </h2>
            <p className="mt-0.5 text-xs text-muted sm:text-sm">
              Live lowest prices and actual supermarket product photos from tracked stores.
            </p>
          </div>
          <Link
            href="/search?q=soybean+oil"
            className="text-xs font-semibold text-brand hover:text-brand-dark sm:text-sm"
          >
            Compare all groceries →
          </Link>
        </div>

        {loading ? (
          <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
            {Array.from({ length: 8 }).map((_, i) => (
              <div
                key={i}
                className="h-80 animate-pulse rounded-2xl border border-line bg-card p-3"
              />
            ))}
          </div>
        ) : staples.length === 0 ? (
          <div className="rounded-2xl border border-line bg-card p-8 text-center text-sm text-muted">
            Live prices are currently refreshing. Try searching above or browse{" "}
            <Link href="/categories" className="font-semibold text-brand underline">
              all categories
            </Link>
            .
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
            {staples.map((item, idx) => {
              const rate = formatUnitRate(item.cheapestPrice, item.sizeValue, item.sizeUnit);
              const detailHref =
                item.productId != null
                  ? `/product/${productSlug({ id: item.productId, name: item.productName })}`
                  : `/search?q=${encodeURIComponent(item.query)}`;
              const isAdded = addedKey === item.query;
              return (
                <article
                  key={item.query}
                  className="product-card-container flex flex-col justify-between overflow-hidden rounded-2xl border border-line bg-card shadow-soft transition-colors hover:border-line-strong"
                >
                  <div className="p-3 sm:p-4">
                    <div className="relative">
                      <Link href={detailHref} className="block">
                        <ProductPhoto
                          urls={item.imageUrls}
                          alt={item.displayName}
                          priority={idx < 2}
                          width={320}
                          height={320}
                          className="aspect-square w-full rounded-xl border-line/70 p-3"
                          fallbackLabel={item.displayName}
                        />
                      </Link>
                      {item.savings >= 10 && (
                        <span className="absolute left-2 top-2 rounded-full bg-save px-2 py-0.5 text-[11px] font-bold text-white shadow-sm">
                          ৳{Math.round(item.savings)} সাশ্রয়
                        </span>
                      )}
                    </div>

                    <div className="mt-3">
                      <Link
                        href={detailHref}
                        className="line-clamp-2 font-display text-sm font-bold leading-snug text-ink hover:text-brand sm:text-base"
                      >
                        {item.displayName}
                      </Link>
                      <p className="mt-0.5 truncate text-xs text-muted">
                        {item.cheapestBrand ? (
                          <span className="font-medium capitalize text-ink">
                            {item.cheapestBrand} ·{" "}
                          </span>
                        ) : null}
                        {item.offerCount} {item.offerCount === 1 ? "offer" : "offers"} ·{" "}
                        {item.storeCount} {item.storeCount === 1 ? "store" : "stores"}
                      </p>
                    </div>

                    <div className="mt-3 flex flex-wrap items-baseline justify-between gap-1">
                      <div className="flex items-baseline gap-1.5">
                        <span className="tnum text-lg font-extrabold text-ink sm:text-xl">
                          {taka(item.cheapestPrice)}
                        </span>
                        {rate && <span className="tnum text-[11px] text-muted">{rate}</span>}
                      </div>
                    </div>

                    <div className="mt-2">
                      <StoreBadge
                        storeName={item.cheapestStore}
                        displayName={item.cheapestStoreDisplayName}
                        size="sm"
                      />
                    </div>
                  </div>

                  <footer className="flex flex-col gap-2 border-t border-line bg-paper/40 p-2.5 sm:flex-row sm:items-center sm:p-3">
                    <Link
                      href={`/search?q=${encodeURIComponent(item.query)}`}
                      className="inline-flex min-h-[36px] w-full items-center justify-center whitespace-nowrap rounded-lg border border-line bg-card px-2 text-xs font-semibold text-ink transition-colors hover:border-line-strong sm:flex-1"
                    >
                      Compare
                    </Link>
                    <button
                      type="button"
                      onClick={() => handleAdd(item)}
                      className={`inline-flex min-h-[36px] w-full items-center justify-center whitespace-nowrap rounded-lg px-2 text-xs font-bold text-white transition-colors sm:flex-1 ${
                        isAdded ? "bg-save" : "bg-brand hover:bg-brand-dark"
                      }`}
                    >
                      {isAdded ? "Added ✓" : "+ Basket"}
                    </button>
                  </footer>
                </article>
              );
            })}
          </div>
        )}
      </section>

      {/* 3. Real-Photo Category Shelf */}
      <section className="space-y-4">
        <div className="flex items-end justify-between gap-3">
          <div>
            <h2 className="font-display text-xl font-bold tracking-tight text-ink sm:text-2xl">
              ক্যাটাগরি অনুযায়ী বাজার দেখুন
            </h2>
            <p className="mt-0.5 text-xs text-muted sm:text-sm">
              Browse normalized grocery buckets with real product images.
            </p>
          </div>
          <Link
            href="/categories"
            className="shrink-0 text-xs font-semibold text-brand hover:text-brand-dark sm:text-sm"
          >
            All Categories →
          </Link>
        </div>

        <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
          {CORE_CATEGORIES.map((cat) => {
            const count = categoryCounts[cat.key];
            return (
              <Link
                key={cat.key}
                href={`/search?category=${encodeURIComponent(cat.key)}`}
                className="group block"
              >
                <article className="flex h-full items-center gap-3 rounded-2xl border border-line bg-card p-3 shadow-soft transition-colors group-hover:border-line-strong sm:p-3.5">
                  <ProductPhoto
                    urls={CATEGORY_FALLBACK_PHOTOS[cat.key] ?? []}
                    alt={cat.name}
                    width={64}
                    height={64}
                    className="h-14 w-14 rounded-xl border-line/70 p-1 sm:h-16 sm:w-16"
                    fallbackLabel={cat.name}
                  />
                  <div className="min-w-0 flex-1">
                    <h3 className="truncate font-display text-sm font-bold text-ink group-hover:text-brand sm:text-base">
                      {cat.name}
                    </h3>
                    <p className="truncate text-xs text-muted">{cat.bnName}</p>
                    {typeof count === "number" && count > 0 && (
                      <p className="tnum mt-0.5 text-[11px] font-medium text-faint">
                        {count.toLocaleString("en-US")} listings
                      </p>
                    )}
                  </div>
                </article>
              </Link>
            );
          })}
        </div>
      </section>
    </div>
  );
}
