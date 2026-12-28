"use client";

import { add as addToBasket } from "@/lib/basketStore";
import { useState } from "react";

// Small client island for the (otherwise fully server-rendered) product page.
export function AddToBasket({
  productId,
  label,
  imageUrl,
}: {
  productId: number;
  label: string;
  imageUrl?: string | null;
}) {
  const [added, setAdded] = useState(false);

  return (
    <button
      type="button"
      onClick={() => {
        addToBasket({
          productId,
          label,
          quantity: 1,
          imageUrl: imageUrl ?? undefined,
        });
        setAdded(true);
        setTimeout(() => setAdded(false), 1500);
      }}
      className={`inline-flex h-10 items-center rounded-xl px-5 text-sm font-bold text-white transition-colors ${
        added ? "bg-save" : "bg-brand hover:bg-brand-dark"
      }`}
    >
      {added ? "Added to Basket ✓" : "+ Add to Basket"}
    </button>
  );
}
