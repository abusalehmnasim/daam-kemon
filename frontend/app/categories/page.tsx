"use client";

import { ProductPhoto } from "@/components/ProductPhoto";
import { api } from "@/lib/api";
import { CATEGORY_FALLBACK_PHOTOS } from "@/lib/productImages";
import type { CategoryGroupOut } from "@/types";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

export default function CategoriesPage() {
  const [tree, setTree] = useState<CategoryGroupOut[] | null>(null);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .categories()
      .then(setTree)
      .catch((e) => setError(String(e)));
  }, []);

  const totalCategories = useMemo(() => {
    if (!tree) return 0;
    return tree.reduce((acc, g) => acc + g.categories.length, 0);
  }, [tree]);

  const filteredGroups = useMemo(() => {
    if (!tree) return [];
    if (!filter.trim()) return tree;
    const term = filter.toLowerCase().trim();

    return tree
      .map((g) => {
        const matchingCats = g.categories.filter(
          (c) =>
            c.display.toLowerCase().includes(term) ||
            c.key.toLowerCase().includes(term) ||
            c.subcategories.some((sc) => sc.display.toLowerCase().includes(term))
        );
        return { ...g, categories: matchingCats };
      })
      .filter((g) => g.categories.length > 0);
  }, [tree, filter]);

  if (error) {
    return (
      <div className="rounded-2xl border border-error/30 bg-error-weak p-10 text-center">
        <p className="text-sm font-semibold text-ink">Couldn&apos;t load categories.</p>
        <button
          type="button"
          onClick={() => {
            setError(null);
            setTree(null);
            api
              .categories()
              .then(setTree)
              .catch((e) => setError(String(e)));
          }}
          className="mt-4 rounded-xl bg-ink px-5 py-2.5 text-xs font-bold text-white hover:bg-brand"
        >
          Try Again
        </button>
      </div>
    );
  }

  if (!tree) {
    return (
      <div className="space-y-6">
        <div className="h-8 w-48 animate-pulse rounded-lg bg-line" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 8 }).map((_, i) => (
            <div key={i} className="h-32 animate-pulse rounded-2xl border border-line bg-card" />
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-10">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-display text-3xl font-bold tracking-tight text-ink">
              Browse Categories
            </h1>
            <span className="rounded-full bg-brand-weak px-2.5 py-0.5 text-xs font-semibold text-brand">
              {totalCategories} Categories
            </span>
          </div>
          <p className="mt-1 text-sm text-muted">
            All grocery buckets, cross-matched across 5 supermarkets.
          </p>
        </div>

        <div className="w-full sm:w-72">
          <input
            type="search"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter categories (e.g. oil, rice, dal)..."
            aria-label="Filter categories"
            className="h-11 w-full rounded-xl border border-line bg-card px-4 text-sm text-ink placeholder:text-faint shadow-soft focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/15"
          />
        </div>
      </header>

      {filteredGroups.length === 0 ? (
        <div className="rounded-2xl border border-line bg-card p-12 text-center text-sm text-muted shadow-soft">
          No categories found matching &ldquo;{filter}&rdquo;.
        </div>
      ) : (
        filteredGroups.map((group) => (
          <section key={group.group} className="space-y-3">
            <h2 className="text-xs font-bold uppercase tracking-wider text-muted">{group.group}</h2>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {group.categories.map((c) => (
                <CategoryCard key={c.key} c={c} />
              ))}
            </div>
          </section>
        ))
      )}
    </div>
  );
}

function CategoryCard({ c }: { c: CategoryGroupOut["categories"][number] }) {
  const empty = c.listing_count === 0;
  const photos = CATEGORY_FALLBACK_PHOTOS[c.key];
  return (
    <article
      className={`group flex h-full flex-col justify-between rounded-2xl border border-line bg-card p-4 shadow-soft transition-colors hover:border-line-strong ${
        empty ? "opacity-55" : ""
      }`}
    >
      <div className="flex items-start gap-3">
        {!empty && photos && photos.length > 0 && (
          <ProductPhoto
            urls={photos}
            alt={c.display}
            width={48}
            height={48}
            className="h-12 w-12 rounded-lg p-1"
            fallbackLabel={c.display}
          />
        )}
        <div className="min-w-0 flex-1">
          <Link
            href={`/search?category=${encodeURIComponent(c.key)}`}
            className="font-display text-base font-bold leading-snug text-ink group-hover:text-brand"
          >
            {c.display}
          </Link>
          <p className="tnum mt-0.5 text-xs text-muted">
            {empty ? "Not yet stocked" : `${c.listing_count.toLocaleString("en-US")} listings`}
          </p>
        </div>
      </div>

      {c.subcategories.length > 0 && (
        <ul className="mt-3 flex flex-wrap gap-1.5 border-t border-line pt-3">
          {c.subcategories.slice(0, 5).map((sc) => (
            <li key={sc.key}>
              <Link
                href={`/search?category=${encodeURIComponent(c.key)}&subcategory=${encodeURIComponent(sc.key)}`}
                className="inline-block rounded-full border border-line bg-paper px-2.5 py-0.5 text-[11px] font-medium text-muted transition-colors hover:border-line-strong hover:text-ink"
              >
                {sc.display}
              </Link>
            </li>
          ))}
          {c.subcategories.length > 5 && (
            <li className="self-center px-1 text-[11px] font-semibold text-faint">
              +{c.subcategories.length - 5}
            </li>
          )}
        </ul>
      )}
    </article>
  );
}
