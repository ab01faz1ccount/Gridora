"""A small corpus of messy Persian tables with the operation a person would pick. Reports the hit rate (the wanted rule in
the top 3) and demands that tidy tables get no suggestions. New real-world cases belong here."""
from __future__ import annotations

import datetime as dt

import polars as pl

from gridora_dataops.suggest import suggest_frame

Y = "\u064a"  # Arabic yeh
K = "\u0643"  # Arabic kaf

CITIES = ["تهران"] * 6 + ["اصفهان"] * 5 + ["شیراز"] * 4


def hr_export() -> pl.DataFrame:
    return pl.DataFrame({"نام": ["علی ", " سارا", "رضا  احمدی", "مریم"], "شهر": ["تهران", "تهران", "شیراز", "اصفهان"]})


def arabic_letters() -> pl.DataFrame:
    return pl.DataFrame({"نام": [f"عل{Y}", f"{K}ارم{Y}ن", "سارا", "نازنین"], "واحد": ["مالی", "فنی", "فنی", "مالی"]})


def invoice() -> pl.DataFrame:
    return pl.DataFrame({"مبلغ": ["1250000", "980000", "450000", "1100000"],
                         "تاریخ": ["2026-11-01", "2026-11-03", "2026-11-09", "2026-11-12"]})


def thousands() -> pl.DataFrame:
    return pl.DataFrame({"قیمت": ["1,200", "3,400", "560", "12,000", "900"], "کالا": ["الف", "ب", "ج", "د", "ه"]})


def jalali_text() -> pl.DataFrame:
    return pl.DataFrame({"تاریخ ثبت": ["1405/08/23", "1405/08/24", "1405/09/01", "1405/09/02"], "ردیف": ["a", "b", "c", "d"]})


def duplicate_customers() -> pl.DataFrame:
    return pl.DataFrame({"مشتری": ["الف", "ب", "الف", "ج", "ب"], "تلفن": ["1", "2", "1", "3", "2"]})


def grouped_report() -> pl.DataFrame:
    return pl.DataFrame({"منطقه": ["شمال", None, None, "جنوب", None, None, None, "شرق", None, None],
                         "فروش": list(range(10))})


def mixed_digits() -> pl.DataFrame:
    return pl.DataFrame({"تعداد": ["۱۲", "۳۴", "۵۶", "78", "۹۰"], "کد": ["a", "b", "c", "d", "e"]})


def tags() -> pl.DataFrame:
    return pl.DataFrame({"برچسب": ["الف,ب", "ج,د,ه", "الف,ج", "ب,ه"], "مورد": ["1", "2", "3", "4"]})


def split_names() -> pl.DataFrame:
    return pl.DataFrame({"نام": ["علی", "سارا"], "نام خانوادگی": ["رضایی", "احمدی"]})


def city_typo() -> pl.DataFrame:
    return pl.DataFrame({"شهر": CITIES + ["اصفهانن"]})


CASES = [  # (frame, rules of which at least one must be in the top 3)
    (hr_export, {"spaces"}), (arabic_letters, {"arabic_letters"}), (invoice, {"numbers_as_text", "dates_as_text"}),
    (thousands, {"numbers_as_text"}), (jalali_text, {"jalali_dates"}), (duplicate_customers, {"duplicates"}),
    (grouped_report, {"fill_down"}), (mixed_digits, {"mixed_digits"}), (tags, {"delimited"}),
    (split_names, {"name_parts"}), (city_typo, {"similar_spelling"}),
]


def test_hit_rate_on_the_messy_corpus() -> None:
    misses = []
    for make, wanted in CASES:
        top3 = {s.rule for s in suggest_frame(make(), None, 3)[0]}
        if not wanted & top3:
            misses.append((make.__name__, sorted(top3)))
    rate = 1 - len(misses) / len(CASES)
    assert rate >= 0.9, f"hit rate {rate:.0%}: {misses}"


def test_a_combined_mess_gets_every_issue_within_the_top_eight() -> None:
    f = pl.DataFrame({
        "نام": ["علی ", f"سار{Y}", "رضا", "علی "], "مبلغ": ["1,200", "3,400", "560", "1,200"],
        "تاریخ": ["1405/08/23", "1405/08/24", "1405/09/01", "1405/08/23"],
    })
    got = {s.rule for s in suggest_frame(f, None, 8)[0]}
    assert {"duplicates", "spaces", "arabic_letters", "numbers_as_text", "jalali_dates"} <= got


def test_tidy_tables_get_no_suggestions() -> None:
    tidy = [
        pl.DataFrame({"نام": ["علی", "سارا", "رضا", "مریم"], "شهر": ["تهران", "شیراز", "تهران", "اصفهان"], "سن": [30, 25, 41, 36]}),
        pl.DataFrame({"تاریخ": [dt.date(2026, 11, d) for d in range(1, 6)], "فروش": [10.5, 11.0, 9.0, 14.25, 8.0]}),
        pl.DataFrame({"کد کالا": ["0012", "0013", "0014"], "تلفن": ["09121234567", "09351234567", "09101234567"],
                      "توضیح": ["الف", "ب", "ج"]}),
        pl.DataFrame({"محصول": ["دفتر", "خودکار", "مداد", "پوشه"], "تعداد": ["12", "7", "30", "5"]}).with_columns(
            pl.col("تعداد").cast(pl.Int64)),
        pl.DataFrame({"عنوان": ["گزارش فروش ماه اول سال", "گزارش فروش ماه دوم سال", "گزارش هزینه‌ها", "گزارش حقوق"]}),
    ]
    for i, f in enumerate(tidy):
        assert suggest_frame(f, None, 10)[0] == [], (i, [s.rule for s in suggest_frame(f, None, 10)[0]])
