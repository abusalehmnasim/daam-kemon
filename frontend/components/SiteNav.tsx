"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useBasket } from "@/lib/useBasket";

const LINKS = [
  { href: "/", label: "Explore" },
  { href: "/categories", label: "Categories" },
  { href: "/basket", label: "Basket" },
];

export function SiteNav() {
  const pathname = usePathname();
  const { totalCount } = useBasket();

  return (
    <nav aria-label="Primary" className="hidden flex-wrap items-center gap-1 text-sm sm:flex">
      {LINKS.map((l) => {
        const isBasket = l.href === "/basket";
        const active =
          l.href === "/" ? pathname === "/" || pathname === "/search" : pathname.startsWith(l.href);
        return (
          <Link
            key={l.href}
            href={l.href}
            aria-current={active ? "page" : undefined}
            className={`relative flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors sm:px-3.5 sm:text-sm ${
              active ? "bg-ink text-white" : "text-muted hover:bg-paper hover:text-ink"
            }`}
          >
            <span>{l.label}</span>
            {isBasket && totalCount > 0 && (
              <span className="flex h-5 min-w-[20px] items-center justify-center rounded-full bg-save px-1.5 text-[10px] font-bold text-white">
                {totalCount}
              </span>
            )}
          </Link>
        );
      })}
    </nav>
  );
}
