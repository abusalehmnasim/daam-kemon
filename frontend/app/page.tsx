import { BazaarBundles } from "@/components/BazaarBundles";
import { HomeLiveDiscovery } from "@/components/HomeLiveDiscovery";
import { StoreMatrix } from "@/components/StoreMatrix";
import { getHomeDiscoveryData } from "@/lib/server-api";

export const revalidate = 1800;

export default async function HomePage() {
  const { staples, categoryCounts } = await getHomeDiscoveryData();

  return (
    <div className="space-y-12 sm:space-y-14">
      <HomeLiveDiscovery initialStaples={staples} initialCategoryCounts={categoryCounts} />

      <BazaarBundles />

      <StoreMatrix />

      <section className="grid gap-4 sm:grid-cols-3">
        <article className="rounded-2xl border border-line bg-card p-5 shadow-soft">
          <h3 className="font-display text-base font-bold text-ink">Canonical Matching</h3>
          <p className="mt-1.5 text-xs leading-relaxed text-muted sm:text-sm">
            Whether a store lists &ldquo;Fresh Soyabean 5L&rdquo; or &ldquo;রূপচাঁদা ৫ লিটার&rdquo;,
            listings are normalized into one bucket so you compare true equivalents.
          </p>
        </article>

        <article className="rounded-2xl border border-line bg-card p-5 shadow-soft">
          <h3 className="font-display text-base font-bold text-ink">Multi-Store Basket Split</h3>
          <p className="mt-1.5 text-xs leading-relaxed text-muted sm:text-sm">
            Add your grocery list and we calculate whether buying from one store or splitting across
            two saves more after tiered delivery fees.
          </p>
        </article>

        <article className="rounded-2xl border border-line bg-card p-5 shadow-soft">
          <h3 className="font-display text-base font-bold text-ink">True Per-Unit Pricing</h3>
          <p className="mt-1.5 text-xs leading-relaxed text-muted sm:text-sm">
            Compare exact price per litre, kilogram, or piece across different pack sizes without
            guesswork.
          </p>
        </article>
      </section>
    </div>
  );
}
