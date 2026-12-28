import type { Metadata } from "next";
import Link from "next/link";
import { notFound, permanentRedirect } from "next/navigation";
import { AddToBasket } from "@/components/AddToBasket";
import { PriceSparkline } from "@/components/PriceSparkline";
import { ProductPhoto } from "@/components/ProductPhoto";
import { StoreBadge } from "@/components/StoreBadge";
import { api } from "@/lib/api";
import { collectOfferingImageUrls, collectSingleOfferingUrls } from "@/lib/productImages";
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
  const imageUrls = collectOfferingImageUrls(offerings, p.category);
  const primaryImage = imageUrls[0] ?? null;

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "Product",
    name: p.name,
    ...(primaryImage ? { image: [primaryImage] } : {}),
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

      <nav aria-label="Breadcrumb" className="flex items-center gap-2 text-xs text-muted">
        <Link href="/" className="hover:text-ink">
          Home
        </Link>
        <span>/</span>
        <Link
          href={`/search?category=${encodeURIComponent(p.category)}`}
          className="capitalize hover:text-ink"
        >
          {p.category.replace(/_/g, " ")}
        </Link>
      </nav>

      {/* Product Header Card */}
      <div className="flex flex-col gap-5 rounded-2xl border border-line bg-card p-5 shadow-soft sm:flex-row sm:items-start sm:p-6">
        <ProductPhoto
          urls={imageUrls}
          alt={p.name}
          priority
          width={144}
          height={144}
          className="h-36 w-36 self-start rounded-2xl p-2"
          fallbackLabel={p.name}
        />

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            {p.brand && (
              <span className="rounded-full border border-line bg-paper px-2.5 py-0.5 text-xs font-semibold capitalize text-ink">
                {p.brand}
              </span>
            )}
            {p.is_loose && (
              <span className="rounded-full border border-warn/30 bg-warn-weak px-2.5 py-0.5 text-xs font-semibold text-warn">
                Loose / খোলা
              </span>
            )}
            {maxSavings >= 10 && (
              <span className="rounded-full bg-save px-2.5 py-0.5 text-xs font-bold text-white">
                ৳{Math.round(maxSavings)} পর্যন্ত সাশ্রয়
              </span>
            )}
          </div>
          <h1 className="mt-2 font-display text-2xl font-bold tracking-tight text-ink">{p.name}</h1>
          {low != null ? (
            <p className="mt-1.5 text-sm text-muted">
              From <span className="tnum font-bold text-save-dark">{taka(low)}</span>
              {basis ? ` (${unitPrice(low, basis)})` : ""} across {storeGroups.length}{" "}
              {storeGroups.length === 1 ? "store" : "stores"} ({offerings.length}{" "}
              {offerings.length === 1 ? "listing" : "listings"})
              {group.cheapest_store ? `, cheapest at ${group.cheapest_store}` : ""}.
            </p>
          ) : (
            <p className="mt-1.5 text-sm text-muted">
              Currently out of stock across tracked stores.
            </p>
          )}
          <div className="mt-4">
            <AddToBasket productId={p.id} label={p.name} imageUrl={primaryImage} />
          </div>
        </div>
      </div>

      {history.length >= 2 && <PriceSparkline points={history} />}

      {/* Store-by-Store Comparison */}
      <section className="overflow-hidden rounded-2xl border border-line bg-card shadow-soft">
        <header className="border-b border-line bg-paper/60 px-5 py-4">
          <h2 className="font-display text-base font-bold text-ink">
            Store Price Comparison ({storeGroups.length}{" "}
            {storeGroups.length === 1 ? "Store" : "Stores"})
          </h2>
          <p className="text-xs text-muted">
            Best offer per supermarket, sorted lowest in-stock price first
          </p>
        </header>
        <ul className="divide-y divide-line">
          {storeGroups.map((storeOffers) => {
            const primary = storeOffers[0];
            const extra = storeOffers.slice(1);
            const cheapest = primary.in_stock && low != null && primary.price === low;
            const savings =
              cheapest && high != null && high > primary.price ? high - primary.price : 0;
            const rowPhotos = collectSingleOfferingUrls(primary, offerings, p.category);

            return (
              <li
                key={primary.store_product_id}
                className={`px-4 py-4 text-sm transition-colors sm:px-5 ${
                  cheapest ? "border-l-[3px] border-save bg-save-weak/40" : "hover:bg-paper/40"
                } ${primary.in_stock ? "" : "opacity-60"}`}
              >
                <div className="flex items-start gap-3">
                  <ProductPhoto
                    urls={rowPhotos}
                    alt={primary.name}
                    width={48}
                    height={48}
                    className="h-12 w-12 rounded-lg p-1"
                    fallbackLabel={primary.store_display_name}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <StoreBadge
                            storeName={primary.store_name}
                            displayName={primary.store_display_name}
                            size="sm"
                          />
                          {cheapest && (
                            <span className="shrink-0 rounded-full bg-save px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-white">
                              Cheapest
                            </span>
                          )}
                          {savings >= 10 && (
                            <span className="text-xs font-semibold text-save-dark">
                              (৳{Math.round(savings)} সাশ্রয়)
                            </span>
                          )}
                          {primary.is_sponsored && (
                            <span className="rounded bg-paper px-1.5 py-px text-[10px] text-faint">
                              ad
                            </span>
                          )}
                        </div>
                        <p className="mt-1 truncate text-xs text-muted">{primary.name}</p>
                      </div>

                      <div className="shrink-0 text-right">
                        {primary.in_stock ? (
                          <>
                            <div
                              className={`tnum text-base font-extrabold leading-tight ${
                                cheapest ? "text-save-dark" : "text-ink"
                              }`}
                            >
                              {taka(primary.price)}
                            </div>
                            {primary.original_price && primary.original_price > primary.price ? (
                              <div className="tnum text-xs text-faint line-through">
                                {taka(primary.original_price)}
                              </div>
                            ) : null}
                            {basis && (
                              <div className="tnum text-[11px] text-muted">
                                {unitPrice(primary.price, basis)}
                              </div>
                            )}
                          </>
                        ) : (
                          <span className="text-xs text-faint">Out of stock</span>
                        )}
                      </div>
                    </div>

                    <div className="mt-3 flex items-center justify-between gap-2">
                      {extra.length > 0 ? (
                        <details className="w-full text-xs text-muted">
                          <summary className="cursor-pointer select-none font-semibold text-brand hover:underline">
                            +{extra.length} more {extra.length === 1 ? "offer" : "offers"} at{" "}
                            {primary.store_display_name}
                          </summary>
                          <ul className="mt-2 space-y-1.5 border-l border-line pl-3">
                            {extra.map((ex) => (
                              <li
                                key={ex.store_product_id}
                                className="flex items-center justify-between gap-2 py-1"
                              >
                                <span className="truncate text-ink">{ex.name}</span>
                                <div className="flex shrink-0 items-center gap-3">
                                  <span className="tnum font-bold text-ink">
                                    {ex.in_stock ? taka(ex.price) : "Out of stock"}
                                  </span>
                                  <a
                                    href={api.clickUrl(ex.store_product_id)}
                                    target="_blank"
                                    rel="nofollow sponsored noopener noreferrer"
                                    className="font-semibold text-brand underline hover:text-brand-dark"
                                  >
                                    Visit ↗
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
                        className="inline-flex h-8 shrink-0 items-center gap-1 rounded-lg border border-line bg-card px-3 text-xs font-semibold text-ink transition-colors hover:border-line-strong"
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
      </section>

      {/* Same-Size Alternatives Section */}
      {group.alternatives && group.alternatives.length > 0 && (
        <section className="overflow-hidden rounded-2xl border border-line bg-card p-5 shadow-soft">
          <h2 className="font-display text-base font-bold text-ink">
            একই ক্যাটাগরি ও সাইজের বিকল্প ব্র্যান্ড (Alternatives)
          </h2>
          <p className="mt-0.5 text-xs text-muted">
            Other brands in the same category and size bucket
          </p>
          <ul className="mt-4 divide-y divide-line">
            {group.alternatives.map((alt) => {
              const altStores = new Set(alt.offerings.map((o) => o.store_name)).size;
              const altPhotos = collectOfferingImageUrls(alt.offerings, alt.product.category);
              return (
                <li
                  key={alt.product.id}
                  className="flex items-center justify-between gap-3 py-3 text-sm"
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <ProductPhoto
                      urls={altPhotos}
                      alt={alt.product.name}
                      width={48}
                      height={48}
                      className="h-12 w-12 rounded-lg p-1"
                      fallbackLabel={alt.product.name}
                    />
                    <div className="min-w-0">
                      <Link
                        href={`/product/${productSlug(alt.product)}`}
                        className="block truncate font-semibold text-ink hover:text-brand hover:underline"
                      >
                        {alt.product.name}
                      </Link>
                      <p className="text-xs text-muted">
                        {altStores} {altStores === 1 ? "store" : "stores"}
                        {alt.cheapest_store ? ` · cheapest at ${alt.cheapest_store}` : ""}
                      </p>
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-3">
                    {alt.cheapest_price != null ? (
                      <span className="tnum font-bold text-save-dark">
                        {taka(alt.cheapest_price)}
                      </span>
                    ) : (
                      <span className="text-xs text-faint">Out of stock</span>
                    )}
                    <Link
                      href={`/product/${productSlug(alt.product)}`}
                      className="rounded-lg border border-line bg-paper px-3 py-1.5 text-xs font-semibold text-ink hover:border-line-strong"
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

      <p className="text-xs text-faint">
        Prices are collected automatically and may lag store changes. Daam Kemon is independent and
        not affiliated with the listed stores.
      </p>
    </article>
  );
}
