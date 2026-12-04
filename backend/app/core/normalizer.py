"""
Product normalization: messy store listing string -> structured product attrs.

A scraped listing on Chaldal might be:
    "Rupchanda Soyabean Oil (5 Litre)"
On Shwapno:
    "Rupchanda Soybean Oil 5L"
On Pandamart:
    "তেল রূপচাঁদা সয়াবিন ৫ লিটার"

The normalizer's job: produce the same NormalizedProduct dict for all three,
so the matcher can group them. It is intentionally NOT smart — every rule is
explicit and easy to read. ML/embeddings live in matcher.py, on top of this.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass
from typing import Optional

from .categories import (
    CANONICAL_TO_ALIASES,
    CATEGORIES,
    find_brand,
    find_category,
    find_subcategory,
)

# --- Bangla numeral & unit translation -------------------------------------

BENGALI_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

BENGALI_UNIT_TO_EN = {
    "লিটার": "litre",
    "মিলি":  "ml",
    "কেজি":  "kg",
    "গ্রাম": "g",
    "টা":    "pcs",
    "টি":    "pcs",
    "পিস":   "pcs",
    "প্যাকেট": "pack",
    "ডজন":   "dozen",
}

# Letter-boundary patterns for Bengali units so "টা" does not false-match inside "আটা" or "বাটা"
_BENGALI_UNIT_PATTERNS = [
    (re.compile(r"(?<![a-zA-Zঀ-৿])" + re.escape(bn) + r"(?![a-zA-Zঀ-৿])"), en)
    for bn, en in sorted(BENGALI_UNIT_TO_EN.items(), key=lambda x: len(x[0]), reverse=True)
]

# Unit canonicalization. We always normalize to ml / g / pcs for math.
UNIT_ALIASES = {
    "l":      ("L",   1000.0),
    "lt":     ("L",   1000.0),
    "ltr":    ("L",   1000.0),
    "ltrs":   ("L",   1000.0),
    "litre":  ("L",   1000.0),
    "litres": ("L",   1000.0),
    "liter":  ("L",   1000.0),
    "liters": ("L",   1000.0),
    "ml":     ("ML",  1.0),
    "milliliter":  ("ML", 1.0),
    "milliliters": ("ML", 1.0),
    "millilitre":  ("ML", 1.0),
    "millilitres": ("ML", 1.0),
    "kg":     ("KG",  1000.0),
    "kgs":    ("KG",  1000.0),
    "kilogram":  ("KG", 1000.0),
    "kilograms": ("KG", 1000.0),
    "g":      ("G",   1.0),
    "gm":     ("G",   1.0),
    "gms":    ("G",   1.0),
    "gram":   ("G",   1.0),
    "grams":  ("G",   1.0),
    "pc":     ("PCS", 1.0),
    "pcs":    ("PCS", 1.0),
    "piece":  ("PCS", 1.0),
    "pieces": ("PCS", 1.0),
}

# When the count is "1 dozen", convert.
COUNT_WORDS = {"dozen": ("PCS", 12.0), "ডজন": ("PCS", 12.0)}


# --- Regexes ---------------------------------------------------------------

# Captures things like: "5 L", "500ml", "1.5 kg", "12 pcs", "১ লিটার"
_SIZE_RE = re.compile(
    r"""
    (?P<value>\d+(?:[.,]\d+)?)        # number, allow decimal w/ . or ,
    \s*
    (?P<unit>
        litres?|liters?|ltrs?|ltr|lt|l |
        millilit(?:re|er)s?|ml |
        kgs?|kilograms?|kg |
        grams?|gms?|gm|g |
        pieces?|pcs?|pc |
        dozen
    )\b
    """,
    re.IGNORECASE | re.VERBOSE,
)

# Strip the typical noise tokens stores tack onto names
_NOISE_RE = re.compile(
    r"\b(?:premium|imported|local|new|special|combo|offer|pack of \d+|family pack|"
    r"value pack|economy pack|jar|bottle|pouch|tin|can|polybag|polythene)\b",
    re.IGNORECASE,
)
_PUNCT_RE = re.compile(r"[()\[\]\"'.,;:/\\!?]")
_MULTI_SPACE_RE = re.compile(r"\s+")


@dataclass
class NormalizedProduct:
    """Structured view of a noisy store listing."""
    raw_name: str
    normalized_name: str         # the cleaned, lowercased, deduped name w/o size
    category: Optional[str]
    subcategory: Optional[str]
    brand: Optional[str]
    size_value: Optional[float]
    size_unit: Optional[str]     # canonical: L, ML, KG, G, PCS
    base_unit_qty: Optional[float]   # quantity in base unit (ml/g/pcs) for per-unit math
    is_loose: bool
    unique_code: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


def _translate_bangla(text: str) -> str:
    """Replace Bangla digits + common units with English equivalents."""
    text = text.translate(BENGALI_DIGITS)
    for pat, en in _BENGALI_UNIT_PATTERNS:
        text = pat.sub(" " + en + " ", text)
    return text


def _pre_clean(text: str) -> str:
    """Unicode + Bangla + lowercase + whitespace, but WITHOUT stripping
    punctuation — so decimal separators in sizes ("1.5 l") survive until
    _extract_size has consumed them. Stripping "." first turns "1.5" into
    "1 5" and the size parses as 5, silently corrupting the match bucket."""
    text = unicodedata.normalize("NFKC", text)
    text = _translate_bangla(text)
    text = text.lower()
    return _MULTI_SPACE_RE.sub(" ", text).strip()


def _clean(text: str) -> str:
    text = _pre_clean(text)
    text = _PUNCT_RE.sub(" ", text)
    text = _NOISE_RE.sub(" ", text)
    return _MULTI_SPACE_RE.sub(" ", text).strip()


def _extract_size(text: str) -> tuple[Optional[float], Optional[str], Optional[float], str]:
    """Find the first plausible size and return (value, canonical_unit, base_qty, text_without_size).

    Multiple matches: we take the *largest* match by base quantity. Store names
    sometimes include packaging text ("12 x 1 L"); the real-world size is the
    larger figure most of the time.
    """
    best = None  # (base_qty, value, canonical_unit, match)
    for m in _SIZE_RE.finditer(text):
        try:
            value = float(m.group("value").replace(",", "."))
        except ValueError:
            continue
        unit_raw = m.group("unit").lower()
        if unit_raw in COUNT_WORDS:
            canonical, mult = COUNT_WORDS[unit_raw]
            base_qty = value * mult
        else:
            canonical, mult = UNIT_ALIASES[unit_raw]
            base_qty = value * mult
        cand = (base_qty, value, canonical, m)
        if best is None or base_qty > best[0]:
            best = cand

    if best is None:
        return None, None, None, text

    base_qty, value, canonical, match = best
    stripped = (text[: match.start()] + " " + text[match.end():]).strip()
    stripped = _MULTI_SPACE_RE.sub(" ", stripped)
    return value, canonical, base_qty, stripped


# Hints that a listing is loose / unpackaged
# Hints that a listing is loose / unpackaged
_LOOSE_HINTS = ("loose", "open", "khola", "খোলা", "কাঁচা")

# Categories where a single brand sells distinct flavors/product lines at the same size
_VARIANT_CATEGORIES = {
    "biscuits", "chips", "chanachur", "chocolate_candy", "rusk_toast",
    "noodles", "juice", "soft_drink", "drink_mix", "tea", "coffee",
    "soap", "shampoo", "skin_care", "oral_care", "detergent", "dishwash",
    "surface_cleaners", "ready_mix", "soups_stock", "spreads", "pickles",
    "sauces_other", "tomato_sauce", "ice_cream", "frozen_snacks",
}

_VARIANT_KEYWORDS: dict[str, list[str]] = {
    "mango": ["mango", "aam", "আম"],
    "orange": ["orange", "malta", "কমলা"],
    "litchi": ["litchi", "lychee", "লিচু"],
    "apple": ["apple", "আপেল"],
    "pineapple": ["pineapple", "আনারস"],
    "strawberry": ["strawberry", "স্ট্রবেরি"],
    "pomegranate": ["pomegranate", "dalim", "ডালিম"],
    "tamarind": ["tamarind", "tetul", "তেঁতুল"],
    "guava": ["guava", "পেয়ারা"],
    "lemon": ["lemon", "lime", "লেবু"],
    "vanilla": ["vanilla", "ভ্যানিলা"],
    "chocolate": ["chocolate", "choco", "চকলেট"],
    "butter": ["butter", "মাখন"],
    "cheese": ["cheese", "চিজ"],
    "buldak": ["buldak", "fire"],
    "naga": ["naga", "নাগা"],
    "bbq": ["bbq", "barbecue", "বারবিকিউ"],
    "cream_onion": ["cream onion", "sour cream"],
    "toast": ["toast", "rusk", "টোস্ট"],
    "wafer": ["wafer", "ওয়েফার"],
    "bourbon": ["bourbon"],
    "marie": ["marie", "মেরি"],
    "digestive": ["digestive"],
    "horlicks": ["horlicks", "হরলিক্স"],
    "lexus": ["lexus", "লেক্সাস"],
    "nutty": ["nutty", "peanut", "cashew", "badam"],
    "smart": ["smart"],
    "supreme": ["supreme"],
    "english_breakfast": ["english breakfast"],
    "earl_grey": ["earl grey"],
    "mint": ["mint", "পুদিনা"],
    "tulsi": ["tulsi", "তুলসী"],
    "original": ["original"],
    "nourishing": ["nourishing", "nourish"],
    "aloe": ["aloe", "অ্যালোভেরা"],
    "papaya": ["papaya", "পেঁপে"],
    "cucumber": ["cucumber", "শসা"],
    "firni": ["firni", "ফিরনি"],
    "faluda": ["faluda", "ফালুদা"],
    "haleem": ["haleem", "হালিম"],
    "payesh": ["payesh", "পায়েস"],
}

_VARIANT_PATTERNS = {
    v: [
        re.compile(r"(?<![a-zA-Z\u0980-\u09ff])" + re.escape(kw) + r"(?![a-zA-Z\u0980-\u09ff])", re.IGNORECASE)
        for kw in kws
    ]
    for v, kws in _VARIANT_KEYWORDS.items()
}

_SLUG_NOISE = {
    "bd", "in", "th", "my", "tr", "es", "ua", "vn", "cn", "pkt", "pack",
    "gm", "kg", "ml", "ltr", "lt", "pcs", "pc", "free", "buy", "get",
}


def _format_base_size(base_unit_qty: Optional[float], size_unit: Optional[str]) -> str:
    if base_unit_qty is None or not size_unit:
        return "nosize"
    u = size_unit.upper()
    family = "ml" if u in ("L", "ML") else ("g" if u in ("KG", "G") else "pcs")
    q = float(base_unit_qty)
    val = int(round(q)) if abs(q - round(q)) < 0.05 else round(q, 1)
    return f"{val}{family}"


def extract_variant(
    category: Optional[str], subcategory: Optional[str], text_lower: str
) -> Optional[str]:
    """Extract a distinguishing flavor/line token for variant-sensitive categories."""
    if not category or category not in _VARIANT_CATEGORIES or not text_lower:
        return None
    for var_key, pats in _VARIANT_PATTERNS.items():
        if var_key == subcategory:
            continue
        if any(p.search(text_lower) for p in pats):
            return var_key
    return None


def _is_commodity(category: str, subcategory: Optional[str], is_loose: bool) -> bool:
    if is_loose:
        return True
    if not CATEGORIES.get(category, {}).get("brands"):
        return True
    if category in ("eggs", "chicken", "beef", "muri", "chira", "khoi"):
        return subcategory is not None or category in ("beef", "muri", "chira", "khoi")
    return False


def build_unique_code(
    category: Optional[str],
    subcategory: Optional[str],
    brand: Optional[str],
    size_unit: Optional[str],
    base_unit_qty: Optional[float],
    is_loose: bool = False,
    normalized_name: str = "",
) -> Optional[str]:
    """Build a deterministic canonical product code for cross-store matching.

    1. Branded staple:          `{brand}:{category}:{sub}:{size_key}`
    2. Branded flavor/variant:  `{brand}:{category}:{sub}:{variant}:{size_key}`
    3. Unbranded commodity:     `{commodity|loose}:{category}:{sub}:{size_key}`
    4. Unbranded packaged:      `unbranded:{category}:{sub}:{name_slug}:{size_key}`
    """
    if not category:
        return None
    size_key = _format_base_size(base_unit_qty, size_unit)
    sub_key = subcategory or "std"

    if brand:
        variant = extract_variant(category, subcategory, normalized_name)
        if variant:
            code = f"{brand}:{category}:{sub_key}:{variant}:{size_key}"
        else:
            code = f"{brand}:{category}:{sub_key}:{size_key}"
        if is_loose:
            code += ":loose"
        return code

    if _is_commodity(category, subcategory, is_loose):
        prefix = "loose" if is_loose else "commodity"
        return f"{prefix}:{category}:{sub_key}:{size_key}"

    tokens = [
        re.sub(r"[^a-z0-9\u0980-\u09ff]+", "", t)
        for t in (normalized_name or "").lower().split()
    ]
    tokens = sorted({t for t in tokens if len(t) > 1 and t not in _SLUG_NOISE})[:4]
    slug = "-".join(tokens) or "item"
    return f"unbranded:{category}:{sub_key}:{slug}:{size_key}"


def normalize(raw_name: str) -> NormalizedProduct:
    """Top-level entry point: messy listing string -> NormalizedProduct."""
    # Extract size from the punctuation-preserving pre-clean so "1.5 l" reads as
    # 1.5 L, not 5 L. Then clean (strip punctuation) for matching + the name.
    pre = _pre_clean(raw_name)
    size_value, size_unit, base_qty, pre_no_size = _extract_size(pre)

    cleaned = _clean(raw_name)
    cleaned_no_size = _clean(pre_no_size)

    category = find_category(cleaned, size_unit=size_unit)
    subcategory = find_subcategory(category, cleaned) if category else None
    brand = find_brand(cleaned, category)

    is_loose = any(h in cleaned for h in _LOOSE_HINTS)

    # The normalized_name is what we'll trigram-match on. Strip the brand from
    # it so two listings of the same product under different brand spellings
    # still trigram-collide. Order tokens deterministically.
    tokens = cleaned_no_size.split()
    if brand:
        brand_tokens = set(brand.split())
        for alias in CANONICAL_TO_ALIASES.get(brand, []):
            brand_tokens.update(alias.split())
        tokens = [t for t in tokens if t not in brand_tokens]
    # Drop one-character noise and de-dup while preserving order
    seen: set[str] = set()
    deduped: list[str] = []
    for t in tokens:
        if len(t) <= 1 or t in seen:
            continue
        seen.add(t)
        deduped.append(t)
    normalized_name = " ".join(deduped)

    return NormalizedProduct(
        raw_name=raw_name,
        normalized_name=normalized_name,
        category=category,
        subcategory=subcategory,
        brand=brand,
        size_value=size_value,
        size_unit=size_unit,
        base_unit_qty=base_qty,
        is_loose=is_loose,
        unique_code=build_unique_code(
            category, subcategory, brand, size_unit, base_qty, is_loose, normalized_name
        ),
    )
