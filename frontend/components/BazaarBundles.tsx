"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { addMultiple as addMultipleToBasket } from "@/lib/basketStore";
import { CATEGORY_FALLBACK_PHOTOS } from "@/lib/productImages";
import { ProductPhoto } from "@/components/ProductPhoto";

const BUNDLES = [
  {
    id: "weekly",
    title: "সাপ্তাহিক নিত্যবাজার",
    subtitle: "Weekly Family Essentials",
    items: [
      {
        label: "5L Soybean Oil",
        query: "5L soybean oil",
        quantity: 1,
        cat: "cooking_oil",
      },
      {
        label: "Miniket Rice 5kg",
        query: "miniket rice 5kg",
        quantity: 1,
        cat: "rice",
      },
      {
        label: "Masoor Dal 1kg",
        query: "masoor dal 1kg",
        quantity: 1,
        cat: "lentils",
      },
      {
        label: "12 Eggs",
        query: "12 eggs",
        quantity: 1,
        cat: "eggs",
      },
      {
        label: "Sugar 1kg",
        query: "sugar 1kg",
        quantity: 1,
        cat: "sugar",
      },
    ],
  },
  {
    id: "breakfast",
    title: "সকালের নাস্তা প্যাক",
    subtitle: "Breakfast & Morning Tea",
    items: [
      {
        label: "12 Eggs",
        query: "12 eggs",
        quantity: 1,
        cat: "eggs",
      },
      {
        label: "Milk Powder 500g",
        query: "dano milk 500g",
        quantity: 1,
        cat: "powdered_milk",
      },
      {
        label: "Tea 400g",
        query: "tea 400g",
        quantity: 1,
        cat: "tea",
      },
      {
        label: "Sugar 1kg",
        query: "sugar 1kg",
        quantity: 1,
        cat: "sugar",
      },
    ],
  },
  {
    id: "bachelor",
    title: "ব্যাচেলর স্পেশাল",
    subtitle: "Quick Monthly Staples",
    items: [
      {
        label: "Soybean Oil 1L",
        query: "soybean oil 1L",
        quantity: 1,
        cat: "cooking_oil",
      },
      {
        label: "12 Eggs",
        query: "12 eggs",
        quantity: 1,
        cat: "eggs",
      },
      {
        label: "Masoor Dal 1kg",
        query: "masoor dal 1kg",
        quantity: 1,
        cat: "lentils",
      },
      {
        label: "Instant Noodles",
        query: "maggi noodles",
        quantity: 1,
        cat: "noodles",
      },
    ],
  },
];

export function BazaarBundles() {
  const router = useRouter();
  const [addingId, setAddingId] = useState<string | null>(null);

  const handleAdd = (bundle: (typeof BUNDLES)[number]) => {
    setAddingId(bundle.id);
    addMultipleToBasket(
      bundle.items.map((it) => ({
        query: it.query,
        label: it.label,
        quantity: it.quantity,
        imageUrl: CATEGORY_FALLBACK_PHOTOS[it.cat]?.[0],
      }))
    );
    setTimeout(() => {
      setAddingId(null);
      router.push("/basket");
    }, 250);
  };

  return (
    <section className="space-y-4">
      <div>
        <h2 className="font-display text-xl font-bold tracking-tight text-ink sm:text-2xl">
          Starter Grocery Lists · রেডি বাজার প্যাক
        </h2>
        <p className="mt-0.5 text-xs text-muted sm:text-sm">
          Load common lists in one click. Live prices and multi-store split savings are calculated
          in Basket.
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        {BUNDLES.map((b) => (
          <article
            key={b.id}
            className="flex flex-col justify-between rounded-2xl border border-line bg-card p-5 shadow-soft transition-colors hover:border-line-strong"
          >
            <div>
              <div className="flex flex-wrap gap-1.5">
                {b.items.map((it) => (
                  <ProductPhoto
                    key={it.query}
                    urls={CATEGORY_FALLBACK_PHOTOS[it.cat] ?? []}
                    alt={it.label}
                    className="h-9 w-9 rounded-lg p-0.5"
                    width={36}
                    height={36}
                    fallbackLabel={it.label}
                  />
                ))}
              </div>

              <h3 className="mt-4 font-display text-lg font-bold text-ink">{b.title}</h3>
              <p className="text-xs text-muted">{b.subtitle}</p>

              <ul className="mt-3 space-y-1.5 border-t border-line pt-3 text-xs text-muted">
                {b.items.map((it) => (
                  <li key={it.query} className="flex items-center justify-between gap-2">
                    <span className="text-ink">{it.label}</span>
                    <span className="text-faint">×{it.quantity}</span>
                  </li>
                ))}
              </ul>
            </div>

            <footer className="mt-5 border-t border-line pt-4">
              <p className="mb-3 text-[11px] text-muted">
                Live prices &amp; split savings calculated in Basket
              </p>
              <button
                type="button"
                onClick={() => handleAdd(b)}
                disabled={addingId === b.id}
                className="flex min-h-[40px] w-full items-center justify-center rounded-xl bg-ink py-2.5 text-xs font-bold text-white transition-colors hover:bg-brand disabled:opacity-50"
              >
                {addingId === b.id ? "Loading Basket…" : "Load List & Compare"}
              </button>
            </footer>
          </article>
        ))}
      </div>
    </section>
  );
}
