"""Tests for the normalizer. These pin down behavior that matters at ingest."""

from app.core.normalizer import normalize


def test_rupchanda_5l_variants_normalize_consistently():
    a = normalize("Rupchanda Soyabean Oil (5 Litre)")
    b = normalize("Rupchanda Soybean Oil 5L")
    c = normalize("Rupchanda Cooking Oil 5000 ml")
    assert a.category == "cooking_oil"
    assert a.brand == "rupchanda" == b.brand == c.brand
    # Size collapses to the same base quantity regardless of unit notation
    assert a.base_unit_qty == 5000.0
    assert b.base_unit_qty == 5000.0
    assert c.base_unit_qty == 5000.0


def test_bengali_numerals_and_units():
    n = normalize("রূপচাঁদা সয়াবিন তেল ৫ লিটার")
    assert n.category == "cooking_oil"
    assert n.brand == "rupchanda"
    assert "রূপচাঁদা" not in n.normalized_name
    assert n.base_unit_qty == 5000.0
    assert n.size_unit == "L"


def test_bengali_brand_canonicalization():
    teer = normalize("তীর আটা ২ কেজি")
    assert teer.category == "flour"
    assert teer.brand == "teer"
    assert "তীর" not in teer.normalized_name

    pran = normalize("প্রাণ গুঁড়া দুধ ৫০০ গ্রাম")
    assert pran.category == "powdered_milk"
    assert pran.brand == "pran"
    assert "প্রাণ" not in pran.normalized_name


def test_cross_category_brand_expansion():
    salt = normalize("ACI Pure Salt 1kg")
    assert salt.category == "salt"
    assert salt.brand == "aci pure"

    biscuit = normalize("Olympic Energy Plus Biscuits 300g")
    assert biscuit.category == "biscuits"
    assert biscuit.brand == "olympic"

    milk = normalize("Fresh Liquid Milk 1 L")
    assert milk.category == "milk"
    assert milk.brand == "fresh"

    noodles = normalize("Samyang 2x Spicy Hot Chicken Ramen 140g")
    assert noodles.category == "noodles"
    assert noodles.brand == "samyang"


def test_fake_brand_bd_not_extracted_from_country_code():
    pickle = normalize("Ahmed Mixed Pickle 400g Jar BD")
    assert pickle.category == "pickles"
    assert pickle.brand == "ahmed"


def test_soap_variant_subcategories_prevent_mismatches():
    from app.core.matcher import CandidateProduct, match

    cool = normalize("Godrej Cinthol Cool Soap 100g")
    lime = normalize("Godrej Cinthol Lime Soap 100g")

    assert cool.category == "soap"
    assert cool.subcategory == "cool"
    assert cool.brand == "godrej"

    assert lime.category == "soap"
    assert lime.subcategory == "lemon"
    assert lime.brand == "godrej"

    # Matcher must not merge cool and lemon scents together as 'same'
    cand = CandidateProduct(
        id=1,
        normalized_name=lime.normalized_name,
        brand=lime.brand,
        category=lime.category,
        subcategory=lime.subcategory,
        size_value=lime.size_value,
        size_unit=lime.size_unit,
        base_unit_qty=lime.base_unit_qty,
        is_loose=lime.is_loose,
    )
    result = match(cool, [cand])
    assert result.confidence < 0.85, f"Scents merged falsely with conf={result.confidence}"


def test_loose_goods_flagged():
    n = normalize("Miniket Rice (Loose) 1 KG")
    assert n.category == "rice"
    assert n.subcategory == "miniket"
    assert n.is_loose is True
    assert n.base_unit_qty == 1000.0


def test_eggs_count_in_pcs():
    n = normalize("Kazi Farms Chicken Egg 12pcs")
    assert n.category == "eggs"
    assert n.brand == "kazi"
    assert n.size_unit == "PCS"
    assert n.base_unit_qty == 12.0


def test_unknown_category_returns_none():
    n = normalize("Some random thing 500g")
    assert n.category is None
    assert n.base_unit_qty == 500.0  # size still parsed


def test_kg_g_size_collapse():
    a = normalize("Fresh Atta 2kg")
    b = normalize("Fresh Atta 2000 grams")
    assert a.base_unit_qty == b.base_unit_qty == 2000.0


def test_decimal_sizes_are_not_corrupted():
    # Regression: "." was stripped before size extraction, so 1.5 -> "1 5" -> 5.
    assert normalize("Mojo Soybean Oil 1.5 L").base_unit_qty == 1500.0
    assert normalize("Farm Fresh Milk 0.5 ltr").base_unit_qty == 500.0
    assert normalize("Miniket Rice 2.5 kg").base_unit_qty == 2500.0
    half = normalize("Fresh Milk 0.5 L")
    assert half.size_value == 0.5 and half.size_unit == "L"


def test_unit_spelling_variants_do_not_crash():
    # Regression: the regex matched "ltrs"/"millilitre" but the alias table
    # lacked the keys, raising KeyError -> 500 on search and aborting scrapes.
    assert normalize("Rupchanda Soybean Oil 5 ltrs").base_unit_qty == 5000.0
    assert normalize("Milk 500 millilitre").base_unit_qty == 500.0
    assert normalize("Juice 250 millilitres").base_unit_qty == 250.0


def test_brand_stripped_from_normalized_name():
    n = normalize("Rupchanda Soyabean Oil 5L")
    assert "rupchanda" not in n.normalized_name
    assert "soyabean" in n.normalized_name or "oil" in n.normalized_name


def test_brand_not_matched_inside_other_word():
    # "rin" is a detergent brand but must NOT be extracted from "spring".
    # (Substring matching used to return "rin" here.)
    n = normalize("Spring Clean Detergent Powder 1kg")
    assert n.category == "detergent"
    assert n.brand != "rin"
    assert n.brand is None


def test_product_type_word_is_not_a_brand():
    # "Sunflower Oil" has no real brand — we must not invent one.
    n = normalize("Sunflower Oil Deshi 1 Litre")
    assert n.category == "cooking_oil"
    assert n.subcategory == "sunflower"
    assert n.brand is None


def test_keyword_collision_regression_guards():
    # 1. Motorcycle oil must not match lentils ("motor")
    moto = normalize("Mobil 1 Racing 4T 10W-40 Full Synthetic Motorcycle engine oil - 1 Liter")
    assert moto.category != "lentils"
    assert moto.category is None

    # 2. Rice cooker appliance must not match grain rice ("rice") with unit L
    cooker = normalize("Vision Rice Cooker with Steamer- 3.0 L REL- Delight Pot SS Body")
    assert cooker.category != "rice"
    assert cooker.category is None

    # 3. Rice bran oil/health drink must resolve to cooking_oil, not rice
    rbo = normalize("Fortune Rice Bran Health 2ltr bd.")
    assert rbo.category == "cooking_oil"
    assert rbo.subcategory == "rice_bran"
    assert rbo.brand == "fortune"

    # 4. Soda with "Zero Sugar" must resolve to soft_drink, not sugar
    soda = normalize("Schweppes Lime Soda Zero Sugar 330Ml. TH")
    assert soda.category == "soft_drink"
    assert soda.category != "sugar"

    # 5. Canned fish in oil (e.g. 185g) must resolve to canned, not cooking_oil
    tuna = normalize("American Natural Tuna Chunk Sunflower Oil 185 gm")
    assert tuna.category == "canned"
    assert tuna.subcategory == "fish"
    assert tuna.category != "cooking_oil"


def test_unique_code_binds_cross_store_branded_staples():
    a = normalize("Fresh Soyabean Oil (5 Litre)")
    b = normalize("Fresh Fortified Soybean Oil 5000 ml")
    c = normalize("ফ্রেশ সয়াবিন তেল ৫ লিটার")
    assert a.unique_code == "fresh:cooking_oil:soybean:5000ml"
    assert a.unique_code == b.unique_code == c.unique_code


def test_unique_code_separates_branded_flavor_variants():
    mango = normalize("Pran Mango Juice 1L")
    litchi = normalize("Pran Litchi Drink 1000ml")
    assert mango.unique_code == "pran:juice:std:mango:1000ml"
    assert litchi.unique_code == "pran:juice:std:litchi:1000ml"
    assert mango.unique_code != litchi.unique_code

    smart = normalize("ACI Smart Detergent Powder 1 kg")
    supreme = normalize("ACI Supreme Detergent Powder 1kg")
    assert smart.unique_code != supreme.unique_code


def test_unique_code_two_tier_unbranded_logic():
    # Tier 1: Commodity / fresh produce / loose goods bind across stores & units
    o1 = normalize("Deshi Onion 1kg")
    o2 = normalize("দেশি পেঁয়াজ ১০০০ গ্রাম")
    assert o1.unique_code == "commodity:onion:deshi:1000g"
    assert o1.unique_code == o2.unique_code

    r1 = normalize("Miniket Rice (Loose) 5 KG")
    r2 = normalize("খোলা মিনিকেট চাল ৫ কেজি")
    assert r1.unique_code == "loose:rice:miniket:5000g"
    assert r1.unique_code == r2.unique_code

    # Tier 2: Unbranded packaged goods keep normalized name slug so different products don't collide
    p1 = normalize("Amon Rice 1 kg")
    p2 = normalize("Sushi Rice 1 kg")
    assert p1.unique_code.startswith("unbranded:rice:")
    assert p2.unique_code.startswith("unbranded:rice:")
    assert p1.unique_code != p2.unique_code


