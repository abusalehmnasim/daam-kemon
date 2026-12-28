import "./globals.css";
import type { Metadata, Viewport } from "next";
import { Noto_Sans_Bengali, Anek_Bangla } from "next/font/google";
import Link from "next/link";
import { SiteNav } from "@/components/SiteNav";
import { FloatingBasketPill } from "@/components/FloatingBasketPill";
import { MobileBottomNav } from "@/components/MobileBottomNav";
import { StoreBadge } from "@/components/StoreBadge";
import { SITE_URL } from "@/lib/site";

const sans = Noto_Sans_Bengali({
  subsets: ["bengali", "latin"],
  // Use variable font (covers weights 100–900); discrete weight arrays emit
  // unencoded semicolons that Google Fonts ESF rejects with HTTP 400.
  variable: "--font-sans",
  display: "swap",
});

const display = Anek_Bangla({
  subsets: ["bengali", "latin"],
  // Use variable font (covers weights 100–800); discrete weights return
  // extensionless /l/font?kit=... URLs from Google Fonts that break next/font.
  variable: "--font-display",
  display: "swap",
});

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: "#F6F5F0",
};

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: "Daam Kemon — Grocery Price Comparison for Bangladesh",
  description:
    "Compare live daily grocery prices across Shwapno, Unimart, Agora, Daraz and Othoba.",
};

const ACTIVE_STORES = ["shwapno", "unimart", "agora", "daraz", "othoba"];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="bn" className={`${sans.variable} ${display.variable}`}>
      <body className="min-h-screen bg-paper font-sans text-ink antialiased">
        <header className="sticky top-0 z-30 border-b border-line bg-card/95 backdrop-blur-md">
          <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
            <Link href="/" className="group flex min-w-0 items-center gap-2.5">
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand font-display text-sm font-bold text-white transition-colors group-hover:bg-brand-dark">
                DK
              </span>
              <div className="min-w-0">
                <div className="flex items-center gap-2 leading-none">
                  <span className="truncate font-display text-lg font-bold tracking-tight text-ink">
                    Daam Kemon
                  </span>
                  <span className="hidden rounded-full bg-brand-weak px-2 py-0.5 text-[11px] font-semibold text-brand sm:inline-block">
                    দাম কেমন
                  </span>
                </div>
                <p className="mt-0.5 hidden truncate text-[11px] text-muted sm:block">
                  ৫টি সুপারশপের লাইভ বাজার দর
                </p>
              </div>
            </Link>

            <SiteNav />
          </div>
        </header>

        <main className="mx-auto max-w-6xl px-4 pb-28 pt-6 sm:px-6 sm:pb-20 sm:pt-8">
          {children}
        </main>

        <FloatingBasketPill />
        <MobileBottomNav />

        <footer className="border-t border-line bg-card pb-24 pt-10 sm:pb-10">
          <div className="mx-auto max-w-6xl px-4 sm:px-6">
            <div className="flex flex-col items-start justify-between gap-6 sm:flex-row sm:items-center">
              <div>
                <div className="flex items-center gap-2">
                  <span className="flex h-7 w-7 items-center justify-center rounded-md bg-brand font-display text-xs font-bold text-white">
                    DK
                  </span>
                  <p className="font-display text-base font-bold text-ink">Daam Kemon · দাম কেমন</p>
                </div>
                <p className="mt-1.5 text-xs text-muted">
                  Daily grocery price comparison for Bangladesh. Updated automatically from store
                  catalogs.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {ACTIVE_STORES.map((st) => (
                  <StoreBadge key={st} storeName={st} size="sm" />
                ))}
              </div>
            </div>

            <div className="mt-6 border-t border-line pt-5 text-[11px] text-faint">
              Daam Kemon is an independent price comparison service and is not affiliated with the
              listed supermarkets.
            </div>
          </div>
        </footer>
      </body>
    </html>
  );
}
