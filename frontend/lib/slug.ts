// Keyword-rich, ID-resolvable slugs: "fresh-soybean-oil-5l-42".
// The trailing integer is the canonical product id — parse it back out to fetch.

export function slugify(text: string): string {
  return text
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[^a-z0-9\s-]/g, "")
    .trim()
    .replace(/\s+/g, "-")
    .replace(/-+/g, "-");
}

export function productSlug(p: { id: number; name: string }): string {
  const base = slugify(p.name) || "product";
  return `${base}-${p.id}`;
}

const MAX_PRODUCT_ID = 2_147_483_647;

export function parseProductId(slug: string): number | null {
  if (!slug || slug.length > 200) return null;
  const match = slug.match(/(?:^|-)([1-9]\d{0,9})$/);
  if (!match) return null;
  if (!slug.includes("-") && !/^[1-9]\d{0,9}$/.test(slug)) return null;
  const id = Number(match[1]);
  return Number.isSafeInteger(id) && id >= 1 && id <= MAX_PRODUCT_ID ? id : null;
}
