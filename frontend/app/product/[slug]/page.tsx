import type { Metadata } from "next";
import Link from "next/link";
import { notFound, permanentRedirect } from "next/navigation";
import { AddToBasket } from "@/components/AddToBasket";
import { PriceSparkline } from "@/components/PriceSparkline";
import { StoreBadge } from "@/components/StoreBadge";
import { api } from "@/lib/api";
import { getProduct, getProductHistory } from "@/lib/server-api";
import { SITE_URL } from "@/lib/site";
import { parseProductId, productSlug } from "@/lib/slug";
import type { ProductGroupOut, ProductOut, StoreOfferingOut } from "@/types";

export const revalidate = 21600;

const CURRENCY = "BDT";

function taka(n: number): string {
  return `৳${Math.round(n).toLocaleString("en-US")}`;
}

function unitBasis(p: ProductOut): { divisor: number; label: string } | null {
  const v = p.size_value;
  if (!v || v <= 0 || !p.size_unit) return null;
  const u = p.size_unit.toUpperCase();
  if (u === "L") return { divisor: v, label: "/L" };
  if (u === "ML") return { divisor: v / 1000, label: "/L" };
  if (u === "KG") return { divisor: v, label: "/kg" };
  if (u === "G") return { divisor: v / 1000, label: "/kg" };
  if (u === "PCS") return { divisor: v, label: p.category === "eggs" ? "/egg" : "/pc" };
  return null;
}

function unitPrice(price: number, basis: { divisor: number; label: string }): string {
  const val = price / basis.divisor;
  const rounded = val >= 100 ? Math.round(val) : Math.round(val * 10) / 10;
  return "৳" + rounded.toLocaleString("en-US") + basis.label;
}

async function load(slug: string): Promise<ProductGroupOut | null> {
  const id = parseProductId(slug);
  if (id === null) return null;
  return getProduct(id);
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const group = await load(slug);
  if (!group) return { title: "Product not found — Daam Kemon" };

  const p = group.product;
  const stores = new Set(group.offerings.map((o) => o.store_name)).size;
  const canonical = `${SITE_URL}/product/${productSlug(p)}`;
  const title = `${p.name} price in Bangladesh — compare ${stores} stores | Daam Kemon`;
  const description =
    group.cheapest_price != null
      ? `Compare ${p.name} prices across ${stores} stores. Cheapest ${taka(group.cheapest_price)}${
          group.cheapest_store ? ` at ${group.cheapest_store}` : ""
        }. Updated daily.`
      : `Compare ${p.name} prices across Bangladeshi online stores. Updated daily.`;

  return {
    title,
    description,
    alternates: { canonical },
    openGraph: { title, description, url: canonical, type: "website" },
  };
}

export default async function ProductPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const group = await load(slug);
  if (!group) notFound();

  const canonicalSlug = productSlug(group.product);
  if (slug !== canonicalSlug) {
    permanentRedirect(`/product/${canonicalSlug}`);
  }

  const p = group.product;
  const history = await getProductHistory(p.id);
  const basis = unitBasis(p);
  const offerings = [...group.offerings].sort(
    (a, b) => Number(!a.in_stock) - Number(!b.in_stock) || a.price - b.price
  );

  // Group offerings by store: primary (cheapest in-stock) per store + any extra offers
  const byStore = new Map<string, StoreOfferingOut[]>();
  for (const off of offerings) {
    const list = byStore.get(off.store_name);
    if (list) list.push(off);
    else byStore.set(off.store_name, [off]);
  }
  const storeGroups = Array.from(byStore.values());

  const inStock = offerings.filter((o) => o.in_stock);
  const prices = inStock.map((o) => o.price);
  const low = prices.length ? Math.min(...prices) : null;
  const high = prices.length ? Math.max(...prices) : null;
  const maxSavings = low != null && high != null && high > low ? high - low : 0;
  const image = offerings.find((o) => o.image_url?.startsWith("https://"))?.image_url ?? null;

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "Product",
    name: p.name,
    ...(image ? { image: [image] } : {}),
    ...(p.brand ? { brand: { "@type": "Brand", name: p.brand } } : {}),
    ...(low != null
      ? {
          offers: {
            "@type": "AggregateOffer",
            priceCurrency: CURRENCY,
            lowPrice: low,
            highPrice: high,
            offerCount: offerings.length,
            availability: inStock.length
              ? "https://schema.org/InStock"
              : "https://schema.org/OutOfStock",
          },
        }
      : {}),
  };

  return (
    <article className="mx-auto max-w-3xl space-y-6">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: JSON.stringify(jsonLd)
            .replace(/</g, "\\u003c")
            .replace(/\u2028/g, "\\u2028")
            .replace(/\u2029/g, "\\u2029"),
        }}
      />

      <nav className="flex items-center gap-2 text-xs text-white/50">
        <Link href="/" className="hover:text-white">
          Home
        </Link>
        <span>/</span>
        <Link
          href={`/search?category=${encodeURIComponent(p.category)}`}
          className="hover:text-white"
        >
          {p.category.replace(/_/g, " ")}
        </Link>
      </nav>

      {/* Product Header Card */}
      <div className="flex flex-col gap-5 rounded-3xl border border-white/15 bg-gradient-to-b from-[#1C120C]/90 via-[#140C08]/95 to-[#0D0704] p-6 text-white shadow-xl backdrop-blur-2xl sm:flex-row sm:items-start">
        {image && (
          <div className="flex h-28 w-28 shrink-0 items-center justify-center self-start overflow-hidden rounded-2xl border border-white/15 bg-white/5 p-2">
            {/* eslint-disable-next-line @next/next/no-img-element -- scraped store-CDN images span arbitrary domains */}
            <img
              src={image}
              alt={p.name}
              width={112}
              height={112}
              loading="lazy"
              referrerPolicy="no-referrer"
              className="h-full w-full object-contain"
            />
          </div>
        )}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            {p.brand && (
              <span className="rounded-full border border-white/15 bg-white/10 px-2.5 py-0.5 text-xs font-bold capitalize text-white/90">
                {p.brand}
              </span>
            )}
            {p.is_loose && (
              <span className="rounded-full border border-amber-400/30 bg-amber-500/10 px-2.5 py-0.5 text-xs font-semibold text-amber-200">
                Loose / খোলা
              </span>
            )}
            {maxSavings >= 10 && (
              <span className="rounded-full bg-save px-2.5 py-0.5 text-xs font-black text-white">
                ৳{Math.round(maxSavings)} পর্যন্ত সাশ্রয়
              </span>
            )}
          </div>
          <h1 className="mt-2 font-display text-2xl font-bold tracking-tight text-white">
            {p.name}
          </h1>
          {low != null ? (
            <p className="mt-1.5 text-sm text-white/70">
              From <span className="font-bold text-save-bright">{taka(low)}</span>
              {basis ? ` (${unitPrice(low, basis)})` : ""} across {storeGroups.length}{" "}
              {storeGroups.length === 1 ? "store" : "stores"} ({offerings.length}{" "}
              {offerings.length === 1 ? "listing" : "listings"})
              {group.cheapest_store ? `, cheapest at ${group.cheapest_store}` : ""}.
            </p>
          ) : (
            <p className="mt-1.5 text-sm text-white/50">
              Currently out of stock across tracked stores.
            </p>
          )}
          <div className="mt-4">
            <AddToBasket productId={p.id} label={p.name} />
          </div>
        </div>
      </div>

      {history.length >= 2 && (
        <div className="rounded-3xl border border-white/15 bg-black/40 p-5 backdrop-blur-xl">
          <PriceSparkline points={history} />
        </div>
      )}

      {/* Store-by-Store Comparison */}
      <section className="overflow-hidden rounded-3xl border border-white/15 bg-gradient-to-b from-[#1C120C]/90 via-[#140C08]/95 to-[#0D0704] text-white shadow-xl backdrop-blur-2xl">
        <header className="flex items-center justify-between border-b border-white/10 bg-black/40 px-5 py-4">
          <div>
            <h2 className="font-display text-base font-bold text-white">
              Store Price Comparison ({storeGroups.length}{" "}
              {storeGroups.length === 1 ? "Store" : "Stores"})
            </h2>
            <p className="text-xs text-white/50">
              Best offer per supermarket, sorted lowest in-stock price first
            </p>
          </div>
        </header>
        <ul className="divide-y divide-white/10">
          {storeGroups.map((storeOffers) => {
            const primary = storeOffers[0];
            const extra = storeOffers.slice(1);
            const cheapest = primary.in_stock && low != null && primary.price === low;
            const savings =
              cheapest && high != null && high > primary.price ? high - primary.price : 0;

            return (
              <li
                key={primary.store_product_id}
                className={`px-5 py-4 text-sm transition-colors ${
                  cheapest ? "border-l-2 border-save bg-save-weak/5" : "hover:bg-white/5"
                } ${primary.in_stock ? "" : "opacity-50"}`}
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <StoreBadge
                        storeName={primary.store_name}
                        displayName={primary.store_display_name}
                        size="sm"
                      />
                      {cheapest && (
                        <span className="shrink-0 rounded-full bg-save px-2 py-0.5 text-[10px] font-black uppercase tracking-wide text-white">
                          Cheapest
                        </span>
                      )}
                      {savings >= 10 && (
                        <span className="text-xs font-bold text-save-bright">
                          (৳{Math.round(savings)} সাশ্রয়)
                        </span>
                      )}
                      {primary.is_sponsored && (
                        <span className="rounded bg-white/10 px-1.5 py-px text-[10px] text-white/50">
                          ad
                        </span>
                      )}
                    </div>
                    <p className="mt-1 truncate text-xs text-white/70">{primary.name}</p>
                  </div>

                  <div className="shrink-0 text-right">
                    {primary.in_stock ? (
                      <>
                        <div
                          className={`tnum text-base font-black leading-tight ${
                            cheapest ? "text-save-bright" : "text-white"
                          }`}
                        >
                          {taka(primary.price)}
                        </div>
                        {primary.original_price && primary.original_price > primary.price ? (
                          <div className="tnum text-xs text-white/40 line-through">
                            {taka(primary.original_price)}
                          </div>
                        ) : null}
                        {basis && (
                          <div className="tnum text-[11px] text-white/50">
                            {unitPrice(primary.price, basis)}
                          </div>
                        )}
                      </>
                    ) : (
                      <span className="text-xs text-white/40">Out of stock</span>
                    )}
                  </div>
                </div>

                <div className="mt-3 flex items-center justify-between gap-2">
                  {extra.length > 0 ? (
                    <details className="w-full text-xs text-white/60">
                      <summary className="cursor-pointer select-none font-semibold text-orange-300 hover:underline">
                        +{extra.length} more {extra.length === 1 ? "offer" : "offers"} at{" "}
                        {primary.store_display_name}
                      </summary>
                      <ul className="mt-2 space-y-1.5 border-l border-white/15 pl-3">
                        {extra.map((ex) => (
                          <li
                            key={ex.store_product_id}
                            className="flex items-center justify-between gap-2 py-1"
                          >
                            <span className="truncate text-white/70">{ex.name}</span>
                            <div className="flex shrink-0 items-center gap-3">
                              <span className="tnum font-bold text-white">
                                {ex.in_stock ? taka(ex.price) : "Out of stock"}
                              </span>
                              <a
                                href={api.clickUrl(ex.store_product_id)}
                                target="_blank"
                                rel="nofollow sponsored noopener noreferrer"
                                className="underline hover:text-white"
                              >
                                Visit
                              </a>
                            </div>
                          </li>
                        ))}
                      </ul>
                    </details>
                  ) : (
                    <span />
                  )}
                  <a
                    href={api.clickUrl(primary.store_product_id)}
                    target="_blank"
                    rel="nofollow sponsored noopener noreferrer"
                    className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full border border-white/15 bg-white/5 px-3 text-xs font-semibold text-white/80 transition-colors hover:border-white/30 hover:bg-white/10 hover:text-white"
                  >
                    <span>Visit</span>
                  </a>
                </div>
              </li>
            );
          })}
        </ul>
      </section>

      {/* Same-Size Alternatives Section */}
      {group.alternatives && group.alternatives.length > 0 && (
        <section className="overflow-hidden rounded-3xl border border-white/15 bg-black/40 p-5 text-white backdrop-blur-xl">
          <h2 className="font-display text-base font-bold text-white">
            একই ক্যাটাগরি ও সাইজের বিকল্প ব্র্যান্ড (Alternatives)
          </h2>
          <p className="mt-0.5 text-xs text-white/50">
            Other brands in the same category and size bucket
          </p>
          <ul className="mt-4 divide-y divide-white/10">
            {group.alternatives.map((alt) => {
              const altStores = new Set(alt.offerings.map((o) => o.store_name)).size;
              return (
                <li
                  key={alt.product.id}
                  className="flex items-center justify-between gap-3 py-3 text-sm"
                >
                  <div className="min-w-0">
                    <Link
                      href={`/product/${productSlug(alt.product)}`}
                      className="font-semibold text-white hover:text-orange-300 hover:underline"
                    >
                      {alt.product.name}
                    </Link>
                    <p className="text-xs text-white/50">
                      {altStores} {altStores === 1 ? "store" : "stores"}
                      {alt.cheapest_store ? ` · cheapest at ${alt.cheapest_store}` : ""}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-3">
                    {alt.cheapest_price != null ? (
                      <span className="tnum font-bold text-save-bright">
                        {taka(alt.cheapest_price)}
                      </span>
                    ) : (
                      <span className="text-xs text-white/40">Out of stock</span>
                    )}
                    <Link
                      href={`/product/${productSlug(alt.product)}`}
                      className="rounded-full border border-white/15 bg-white/5 px-3 py-1 text-xs font-semibold text-white/80 hover:bg-white/10 hover:text-white"
                    >
                      Compare
                    </Link>
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      <p className="text-xs text-white/40">
        Prices are collected automatically and may lag store changes. Daam Kemon is independent and
        not affiliated with the listed stores.
      </p>
    </article>
  );
}
