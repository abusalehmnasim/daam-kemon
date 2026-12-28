"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useBasket } from "@/lib/useBasket";

export function FloatingBasketPill() {
  const pathname = usePathname();
  const { entries, totalCount } = useBasket();

  if (pathname === "/basket" || entries.length === 0) {
    return null;
  }

  return (
    <aside
      aria-label="Quick Basket"
      className="fixed bottom-20 left-0 right-0 z-40 px-4 sm:bottom-6"
    >
      <div className="mx-auto flex max-w-xl items-center justify-between gap-4 rounded-2xl border border-ink/10 bg-ink p-3 text-white shadow-lg">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-save text-sm font-bold text-white">
            {totalCount}
          </div>
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-white">
              {totalCount} {totalCount === 1 ? "item" : "items"} in basket
            </p>
            <p className="truncate text-xs text-white/70">
              Compare cheapest single store or split delivery
            </p>
          </div>
        </div>

        <Link
          href="/basket"
          className="inline-flex min-h-[40px] shrink-0 items-center gap-1 rounded-xl bg-brand px-4 py-2 text-xs font-bold text-white transition-colors hover:bg-brand-dark"
        >
          <span>Optimize</span>
          <span aria-hidden="true">→</span>
        </Link>
      </div>
    </aside>
  );
}
