// Server-only data fetching for SSR/ISR pages.
//
// Two reasons this is separate from lib/api.ts:
//  1. Server components can't use the relative "/api" rewrite — they need an
//     absolute backend URL (INTERNAL_API_URL, same value the rewrite uses).
//  2. These use Next's `revalidate` cache (ISR), not the client's `no-store`,
//     so product pages serve instantly from the edge even when the backend is
//     cold — and the backend never sees crawler traffic.

import { collectOfferingImageUrls, isRealProductImageUrl } from "@/lib/productImages";
import type { AggregatedGroup, CategoryGroupOut, ProductGroupOut, SearchResponse } from "@/types";

const API_BASE = (
  process.env.INTERNAL_API_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  "http://localhost:8000"
).replace(/\/+$/, "");

// 6h — matches the daily-ish scrape cadence; prices don't move faster than this.
const REVALIDATE = 21600;
const HOME_REVALIDATE = 1800;

// Returns null ONLY for a genuine 404 (product doesn't exist). Any other
// failure — network error, 5xx, cold-start timeout — THROWS, so Next serves the
// last-good ISR page and never caches the failure. Returning null on transient
// errors would make notFound() cache a 404 for the whole revalidate window,
// deindexing a real product every time the backend hiccups.
async function serverFetch<T>(path: string, revalidate = REVALIDATE): Promise<T | null> {
  const res = await fetch(`${API_BASE}${path}`, { next: { revalidate } });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Backend ${res.status} for ${path}`);
  return (await res.json()) as T;
}

export function getProduct(id: number): Promise<ProductGroupOut | null> {
  return serverFetch<ProductGroupOut>(`/products/${id}`);
}

export interface PricePoint {
  day: string; // ISO date
  price: number; // cheapest recorded that day
}

export async function getProductHistory(id: number): Promise<PricePoint[]> {
  // History is enrichment — a failure should never break the product page.
  try {
    return (await serverFetch<PricePoint[]>(`/products/${id}/history`)) ?? [];
  } catch {
    return [];
  }
}

export interface ProductSlugData {
  id: number;
  name: string;
  brand: string | null;
  category: string;
  subcategory: string | null;
}

export async function getProductsForSitemap(): Promise<ProductSlugData[] | null> {
  // Swallow failures here: a transient backend blip should keep the last-good
  // sitemap (ISR) and must never fail the build — not deindex, unlike a page 404.
  try {
    return await serverFetch<ProductSlugData[]>(`/products/sitemap`);
  } catch {
    return null;
  }
}

export async function searchProductsServer(
  q: string,
  opts?: { category?: string; limit?: number }
): Promise<SearchResponse | null> {
  try {
    const params = new URLSearchParams({ q });
    if (opts?.category) params.set("category", opts.category);
    if (opts?.limit) params.set("limit", String(opts.limit));
    return await serverFetch<SearchResponse>(`/search?${params.toString()}`, HOME_REVALIDATE);
  } catch {
    return null;
  }
}

export async function getCategoriesServer(): Promise<CategoryGroupOut[] | null> {
  try {
    return await serverFetch<CategoryGroupOut[]>(`/categories`, HOME_REVALIDATE);
  } catch {
    return null;
  }
}

export interface HomeStapleItem {
  query: string;
  label: string;
  category: string;
  displayName: string;
  sizeValue: number | null;
  sizeUnit: string | null;
  cheapestPrice: number;
  highestPrice: number;
  savings: number;
  cheapestStore: string;
  cheapestStoreDisplayName: string;
  cheapestBrand: string | null;
  storeCount: number;
  offerCount: number;
  productId: number | null;
  productName: string;
  imageUrls: string[];
}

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
  { query: "masoor dal 1kg", label: "Masoor Dal 1kg", category: "lentils", preferredSub: "masoor" },
  { query: "atta 2kg", label: "Atta 2kg", category: "flour", preferredSub: "atta" },
  { query: "sugar 1kg", label: "Sugar 1kg", category: "sugar" },
  { query: "tea 400g", label: "Black Tea 400g", category: "tea", preferredSub: "black" },
];

function selectStapleFromGroups(
  spec: (typeof HOME_STAPLE_SPECS)[number],
  groups: AggregatedGroup[]
): HomeStapleItem | null {
  const candidates = groups
    .map((g) => {
      // Defensively exclude retired Chaldal rows until DB seed marks it inactive.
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

  const best = candidates[0];
  if (!best) return null;

  const cheapest = best.inStock[0];
  const highestPrice = Math.max(...best.inStock.map((o) => o.price));
  const savings = highestPrice > cheapest.price ? highestPrice - cheapest.price : 0;

  return {
    query: spec.query,
    label: spec.label,
    category: best.g.category,
    displayName: best.g.display_name,
    sizeValue: best.g.size_value,
    sizeUnit: best.g.size_unit,
    cheapestPrice: cheapest.price,
    highestPrice,
    savings,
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

export async function getHomeDiscoveryData(): Promise<{
  staples: HomeStapleItem[];
  categoryCounts: Record<string, number>;
}> {
  const [searchResults, categories] = await Promise.all([
    Promise.all(HOME_STAPLE_SPECS.map((s) => searchProductsServer(s.query, { limit: 15 }))),
    getCategoriesServer(),
  ]);

  const staples: HomeStapleItem[] = [];
  for (let i = 0; i < HOME_STAPLE_SPECS.length; i++) {
    const res = searchResults[i];
    if (!res?.groups?.length) continue;
    const item = selectStapleFromGroups(HOME_STAPLE_SPECS[i], res.groups);
    if (item) staples.push(item);
  }

  const categoryCounts: Record<string, number> = {};
  if (categories) {
    for (const grp of categories) {
      for (const c of grp.categories) {
        categoryCounts[c.key] = c.listing_count;
      }
    }
  }

  return { staples, categoryCounts };
}
