// Helpers for selecting and prioritizing real supermarket product photos
// scraped from active Bangladeshi grocery stores (Shwapno, Unimart, Daraz,
// Othoba, Agora). Filters out store placeholder icons and retired CDNs.

export const STORE_IMAGE_PRIORITY: Record<string, number> = {
  shwapno: 1,
  unimart: 2,
  daraz: 3,
  othoba: 4,
  agora: 5,
};

const BLOCKED_IMAGE_MARKERS = [
  "default_img",
  "placeholder",
  "no-image",
  "no_image",
  "chaldn.com",
  "chaldal.com",
];

// Verified HTTP 200 real supermarket pack-shots from live Shwapno/Unimart/Daraz
// CDNs. Used strictly as a last-resort fallback when every offering in a bucket
// has no real image URL or its CDN fails to load.
export const CATEGORY_FALLBACK_PHOTOS: Record<string, string[]> = {
  cooking_oil: [
    "https://static-01.daraz.com.bd/p/030007cef8cc5425ff70b6c19d58cb4d.jpg",
    "https://myadmin.unimart.online/storage/app/public/product/all_img/0263157.webp",
  ],
  rice: [
    "https://myadmin.unimart.online/storage/app/public/product/all_img/0342907.webp",
    "https://d2t8nl1y0ie1km.cloudfront.net/images/thumbs/67878aa8733b6682a0da948c_2401920_1.webp?width=1920&format=webp",
  ],
  eggs: [
    "https://myadmin.unimart.online/storage/app/public/product/all_img/0347176.webp",
    "https://d2t8nl1y0ie1km.cloudfront.net/images/thumbs/6605329955503b55855d83ae_Egg-Loose_1.webp?width=1920&format=webp",
  ],
  powdered_milk: [
    "https://d2t8nl1y0ie1km.cloudfront.net/images/thumbs/65fa9515115075f231ec79a1_Danish-Instant-Full-Cream-Milk-Powder-500gm-Poly_1.webp?width=1920&format=webp",
    "https://myadmin.unimart.online/storage/app/public/product/all_img/376214.webp",
  ],
  milk: ["https://myadmin.unimart.online/storage/app/public/product/all_img/370997.webp"],
  lentils: [
    "https://bd-live-21.slatic.net/kf/S2870b1eb4af745c8b30e0b06715a1d2f4.jpg",
    "https://myadmin.unimart.online/storage/app/public/product/all_img/0266993.webp",
  ],
  sugar: [
    "https://myadmin.unimart.online/storage/app/public/product/all_img/0255674.webp",
    "https://static-01.daraz.com.bd/p/f01318751ececd9b249b059faf8a606b.jpg",
  ],
  flour: [
    "https://d2t8nl1y0ie1km.cloudfront.net/images/thumbs/65fa94dd115075f231ec4fc5_Fresh-Atta-2Kg_1.webp?width=1920&format=webp",
    "https://d2t8nl1y0ie1km.cloudfront.net/images/thumbs/68170eb7063b088136a145ce_Akij-Essential-Atta-2kg_1.webp?width=1920&format=webp",
  ],
  tea: [
    "https://d2t8nl1y0ie1km.cloudfront.net/images/thumbs/65fa94b7115075f231ec4e09_Shwapno-Black-Tea-400gm_1.webp?width=1920&format=webp",
    "https://d2t8nl1y0ie1km.cloudfront.net/images/6952638738648239adbc7b13_Paragon-Premium-Blend-50-Double-Chamber-Tea-Bag_1.webp?width=1920&format=webp",
  ],
  spices: [
    "https://d2t8nl1y0ie1km.cloudfront.net/images/thumbs/65fa95ba115075f231ecc956_ACI-Pure-Garam-Masala-15gm_1.webp?width=1920&format=webp",
  ],
  garam_masala: [
    "https://d2t8nl1y0ie1km.cloudfront.net/images/thumbs/65fa95ba115075f231ecc956_ACI-Pure-Garam-Masala-15gm_1.webp?width=1920&format=webp",
  ],
  soap: [
    "https://d2t8nl1y0ie1km.cloudfront.net/images/69529fa5c276531e009494a4_Acnol-White-Shield-M-H-Soap-75gm-Buy3-Get1-Free_1.webp?width=1920&format=webp",
  ],
  detergent: [
    "https://d2t8nl1y0ie1km.cloudfront.net/images/thumbs/6655ae0c8b70ee8a438344de_ACI-Smart-Detergent-Powder-1kg_1.webp?width=1920&format=webp",
  ],
  noodles: ["https://static-01.daraz.com.bd/p/3802a19c53a25f3a90f63e2051f98539.jpg"],
  biscuits: [
    "https://d2t8nl1y0ie1km.cloudfront.net/images/thumbs/68247482a67440935db059b3_ACI-Fun-Tiny-Toast-180gm-Buy2-Get1-Free_1.webp?width=1920&format=webp",
  ],
  molasses: ["https://static-01.daraz.com.bd/p/7099efb516fc1f522a671e294e4b6155.jpg"],
  salt: [
    "https://d2t8nl1y0ie1km.cloudfront.net/images/thumbs/668fd5d6067663f5e6472f3b_ACI-Pure-Salt-1Kg_1.webp?width=1920&format=webp",
    "https://bd-live-21.slatic.net/kf/Sbd5dec721bf84dafaefd23ec092c850b1.jpg",
  ],
};

export interface ImageCandidate {
  store_name: string;
  image_url?: string | null;
  in_stock?: boolean;
}

export function isRealProductImageUrl(url: string | null | undefined): url is string {
  if (!url || typeof url !== "string") return false;
  const trimmed = url.trim();
  if (!trimmed.startsWith("https://")) return false;
  const lower = trimmed.toLowerCase();
  return !BLOCKED_IMAGE_MARKERS.some((m) => lower.includes(m));
}

function dedupe(urls: string[]): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const u of urls) {
    if (!seen.has(u)) {
      seen.add(u);
      out.push(u);
    }
  }
  return out;
}

export function collectOfferingImageUrls(
  offerings: ImageCandidate[],
  categoryKey?: string | null
): string[] {
  const valid = offerings
    .filter((o) => isRealProductImageUrl(o.image_url))
    .sort((a, b) => {
      const stockDiff = Number(a.in_stock === false) - Number(b.in_stock === false);
      if (stockDiff !== 0) return stockDiff;
      return (STORE_IMAGE_PRIORITY[a.store_name] ?? 9) - (STORE_IMAGE_PRIORITY[b.store_name] ?? 9);
    })
    .map((o) => o.image_url!.trim());

  const fallbacks = categoryKey ? (CATEGORY_FALLBACK_PHOTOS[categoryKey] ?? []) : [];
  return dedupe([...valid, ...fallbacks]);
}

export function collectSingleOfferingUrls(
  offering: ImageCandidate,
  groupOfferings: ImageCandidate[] = [],
  categoryKey?: string | null
): string[] {
  const own = isRealProductImageUrl(offering.image_url) ? [offering.image_url.trim()] : [];
  const rest = collectOfferingImageUrls(groupOfferings, categoryKey);
  return dedupe([...own, ...rest]);
}

export function inferCategoryFromQuery(text?: string | null): string | null {
  if (!text) return null;
  const q = text.toLowerCase();
  if (q.includes("oil") || q.includes("তেল")) return "cooking_oil";
  if (q.includes("rice") || q.includes("miniket") || q.includes("চাল")) return "rice";
  if (q.includes("egg") || q.includes("ডিম")) return "eggs";
  if (q.includes("milk powder") || q.includes("powdered milk") || q.includes("dano"))
    return "powdered_milk";
  if (q.includes("milk") || q.includes("দুধ")) return "milk";
  if (q.includes("dal") || q.includes("lentil") || q.includes("masoor") || q.includes("ডাল"))
    return "lentils";
  if (q.includes("sugar") || q.includes("চিনি")) return "sugar";
  if (q.includes("atta") || q.includes("flour") || q.includes("maida") || q.includes("আটা"))
    return "flour";
  if (q.includes("tea") || q.includes("chai") || q.includes("চা")) return "tea";
  if (q.includes("noodle") || q.includes("maggi") || q.includes("নুডলস")) return "noodles";
  if (q.includes("soap") || q.includes("সাবান")) return "soap";
  if (q.includes("detergent") || q.includes("surf") || q.includes("ডিটারজেন্ট")) return "detergent";
  if (q.includes("salt") || q.includes("লবণ")) return "salt";
  if (q.includes("masala") || q.includes("মসলা")) return "garam_masala";
  if (q.includes("spice")) return "spices";
  if (q.includes("biscuit") || q.includes("বিস্কুট")) return "biscuits";
  if (q.includes("gur") || q.includes("molasses") || q.includes("গুড়")) return "molasses";
  return null;
}
