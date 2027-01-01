"""Which number on a page is the price."""

from __future__ import annotations

from decimal import Decimal

from gridora_api.services.price_scrape import find_price, parse_amount


def test_the_price_is_the_number_beside_the_currency_and_dots_group_thousands() -> None:
    for text, want in (
        ("12.500 تومان", 12500),
        ("۱۲٫", 12),
        ("پک 2 عددی 120,000", 120000),
        ("پک 2 عددی: ۱۲۰٬۰۰۰ تومان", 120000),
        ("تومان 1 250 000", 1250000),
        ("450000.00", 450000),
        ("30% 99,000 تومان", 99000),
    ):
        assert parse_amount(text) == Decimal(want), text


def test_only_whole_words_mark_an_old_price() -> None:
    for name in ("model-price", "price-bold", "golden price", "delivery-price", "price"):
        html = f'<span class="{name}">120,000 تومان</span>'
        assert find_price(html).amount == Decimal(120000), name
    for name in ("price-old", "oldPrice", "was_price", "price--compare", "regular-price"):
        html = f'<span class="{name}">150,000</span><b class="price">120,000</b>'
        assert find_price(html).amount == Decimal(120000), name
