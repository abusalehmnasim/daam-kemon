// Tiny localStorage-backed basket store. No external dep, no overengineering.

import type { BasketItemIn } from "@/types";

const KEY = "daamkemon.basket.v1";

export interface BasketEntry {
  id: string; // local UID, stable across reorders
  productId?: number;
  query?: string;
  label: string; // what we render in the basket list
  quantity: number;
}

function clampQty(qty: number): number {
  if (!Number.isFinite(qty) || qty < 1) return 1;
  return Math.min(1000, Math.floor(qty));
}

function upsertEntry(cur: BasketEntry[], entry: Omit<BasketEntry, "id">): void {
  const qty = clampQty(entry.quantity);
  const normQuery = entry.query?.trim().toLowerCase();
  const existing = cur.find((e) => {
    if (entry.productId != null) return e.productId === entry.productId;
    return e.productId == null && !!normQuery && e.query?.trim().toLowerCase() === normQuery;
  });
  if (existing) {
    existing.quantity = Math.min(1000, existing.quantity + qty);
    return;
  }
  const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  cur.push({ ...entry, quantity: qty, id });
}

export function load(): BasketEntry[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    // Validate shape: a stale/foreign/hand-edited key ("null", an object, an
    // older schema) must not crash every basket render with entries.map().
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (e): e is Record<string, unknown> =>
          !!e && typeof e === "object" && typeof (e as { id?: unknown }).id === "string"
      )
      .map((e) => ({
        id: e.id as string,
        productId: typeof e.productId === "number" ? e.productId : undefined,
        query: typeof e.query === "string" ? e.query : undefined,
        label: typeof e.label === "string" ? e.label : ((e.query as string) ?? "item"),
        quantity: typeof e.quantity === "number" ? clampQty(e.quantity) : 1,
      }));
  } catch {
    return [];
  }
}

export function save(entries: BasketEntry[]) {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(KEY, JSON.stringify(entries));
  window.dispatchEvent(new CustomEvent("daamkemon:basket", { detail: entries }));
}

export function add(entry: Omit<BasketEntry, "id">): BasketEntry[] {
  const cur = load();
  upsertEntry(cur, entry);
  save(cur);
  return cur;
}

export function addMultiple(entries: Omit<BasketEntry, "id">[]): BasketEntry[] {
  const cur = load();
  for (const e of entries) {
    upsertEntry(cur, e);
  }
  save(cur);
  return cur;
}

export function remove(id: string): BasketEntry[] {
  const cur = load().filter((e) => e.id !== id);
  save(cur);
  return cur;
}

export function setQuantity(id: string, quantity: number): BasketEntry[] {
  const qty = clampQty(quantity);
  const cur = load().map((e) => (e.id === id ? { ...e, quantity: qty } : e));
  save(cur);
  return cur;
}

export function toApi(entries: BasketEntry[]): BasketItemIn[] {
  return entries.map((e) => ({
    product_id: e.productId,
    query: e.query,
    quantity: e.quantity,
  }));
}
