"""Regenerates docs/ENGINE_UI_COVERAGE.md from the real engine registry.

Run from the repo root:  python docs/tools/engine_ui_coverage.py
Update UI_FUNCS / OP_UI / FEATURES below in every PR that adds a screen; the percentages follow.
"""
import collections
import pathlib
import sys

root = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / "packages/engine/src"), str(root / "contracts/python")]
from gridora_engine.formula.functions import REGISTRY  # noqa: E402

# Functions a person can reach WITHOUT typing a formula. Add names here when a picker/menu lands.
UI_FUNCS = {"SUM", "AVERAGE", "COUNT", "MAX", "MIN"}  # auto-sum menu (features/workbook/autoSum.ts)
# function library (features/functions/catalog.json)
UI_FUNCS |= {f["id"] for f in __import__("json").load(open(__file__.replace("docs/tools/engine_ui_coverage.py", "apps/web/src/features/functions/catalog.json")))["functions"]}

CATS = {  # module -> Persian category
    "mathfn": "ریاضی", "mathx": "ریاضی پیشرفته و مبنا", "stats": "آمار", "stats2": "آمار و توزیع‌ها",
    "text": "متن", "datefn": "تاریخ (میلادی، شمسی، قمری)", "lookup": "جست‌وجو و مرجع",
    "logical": "منطق", "info": "اطلاعات و بررسی", "financial": "مالی", "financial2": "مالی پیشرفته",
    "arrays2": "آرایه و پایگاه‌داده", "lambdas": "LET / LAMBDA",
}

# (operation id, where the UI reaches it today)
OP_UI = {
    "sort": "نوار کار", "filter": "نوار کار", "remove_duplicates": "نوار کار + سلامت داده",
    "clean_text": "نوار کار + سلامت داده", "split_column": "نوار کار", "merge_columns": "نوار کار",
    "change_type": "نوار کار", "find_replace": "نوار کار", "fill": "نوار کار", "computed_column": "نوار کار",
    "map_values": "نوار کار", "group_aggregate": "نوار کار (تحلیل)", "pivot": "نوار کار (تحلیل)",
    "unpivot": "نوار کار", "join": "نوار کار", "compare_tables": "نوار کار", "convert_calendar": "نوار کار",
}

# (engine/xlsx feature, status, where)
FEATURES = [
    ("ویرایش، واگرد/ازنو، تاریخچه", "yes", "جدول، پنل تاریخچه"),
    ("قالب سلول، حاشیه، ارتفاع سطر، ادغام", "yes", "نوار قالب، پنل‌ها"),
    ("فیلتر سرستون، فریز، جست‌وجو، پر کردن", "yes", "منوی فیلتر، نوار یافتن، دستگیره"),
    ("قوانین رنگ (شرطی ساده)", "partial", "پنل قوانین رنگ؛ مقیاس رنگ/نوار داده/فرمولی فقط نگه داشته می‌شود"),
    ("فهرست کشویی / تیک", "partial", "پنل؛ قانون عددی/تاریخ ساخته نمی‌شود"),
    ("نمودار (ساخته‌شده در گریدورا)", "yes", "سازنده‌ی نمودار، صفحه‌ی تمام‌صفحه"),
    ("نمودار داخل فایل اکسل", "partial", "ستونی/خطی/دایره‌ای/پراکندگی/ناحیه‌ای روی شیت نشان داده می‌شود و به نمودار گریدورا تبدیل می‌شود؛ ترکیبی، سه‌بعدی و محور دوم با هشدار؛ فایل اصلی دست‌نخورده"),
    ("جدول محوری داخل فایل اکسل", "partial", "کادر، اطلاعات منبع و فیلدها و ساخت نسخهٔ گریدورا (یک فیلد ستون و یک مقدار)؛ ویرایش خود جدول فایل ممکن نیست"),
    ("نمودار گریدورا روی شیت", "yes", "جابه‌جایی و تغییر اندازه، منوی راست‌کلیک، نمایش/برداشتن از پنل نمودارها"),
    ("ماکرو (VBA)", "partial", "توضیح در پنل «محتوای فایل اکسل»؛ نگه داشته و در خروجی برمی‌گردد، هرگز اجرا یا ویرایش نمی‌شود"),
    ("شکل و تصویر", "partial", "توضیح و شمارش در پنل «محتوای فایل اکسل»؛ نگه داشته می‌شود ولی روی برگه کشیده نمی‌شود"),
    ("یادداشت و نظر (comment)", "partial", "مثلث روی خانه، متن با نگه‌داشتن ماوس، فهرست و رفتن به خانه؛ فقط‌خواندنی و جای اصلی فایل"),
    ("پیوند بیرونی", "partial", "فهرست مقصدها در پنل «محتوای فایل اکسل»؛ هرگز دنبال نمی‌شود"),
    ("نام‌های تعریف‌شده", "partial", "فهرست با دکمهٔ رفتن به محدوده؛ فقط‌خواندنی"),
    ("جدول اکسل (Excel Table)", "no", "فیلتر روی برگه‌ی دارای جدول رد می‌شود"),
    ("کپی کردن برگه", "yes", "منوی تب برگه؛ خانه‌ها، فرمول، قالب، ادغام، ارتفاع سطر و فهرست کشویی؛ رنگ شرطی، نمودار، کادر متن و یادداشت کپی نمی‌شوند"),
    ("کادر متن شناور", "yes", "لایه‌ی کادر متن"),
    ("قیمت از لینک", "yes", "پنل قیمت"),
    ("چاپ و تنظیم صفحه", "partial", "پنل چاپ؛ تنظیم داخل فایل خوانده نمی‌شود"),
    ("ممیزی فرمول و توضیح خطا", "yes", "پنل سلامت داده / توضیح سلول"),
    ("لینک اشتراک فقط‌خواندنی", "yes", "ناحیه‌ی اشتراک"),
    ("منوی راست‌کلیک", "yes", "سلول، ستون، ردیف، برگه و جعبه‌متن؛ با کیبورد و لمس"),
    ("کتابخانه/انتخابگر تابع، تکمیل خودکار، راهنمای آرگومان", "yes", "کتابخانه‌ی توابع (ریاضی، آمار، متن، تاریخ) و تکمیل خودکار با راهنمای آرگومان"),
]

def pct(n, d):
    return f"{100 * n / d:.1f}٪" if d else "—"

by = collections.defaultdict(list)
for name, spec in REGISTRY.items():
    by[spec.fn.__module__.split(".")[-1]].append(name)
total = len(REGISTRY)
covered = sum(1 for n in REGISTRY if n in UI_FUNCS)
yes = sum(1 for f in FEATURES if f[1] == "yes")
part = sum(1 for f in FEATURES if f[1] == "partial")
ops_n = len(OP_UI)

L = []
L.append("# پوشش موتور در رابط (Engine ↔ UI coverage)\n")
L.append("> این فایل با `python docs/tools/engine_ui_coverage.py` از رجیستری واقعی موتور ساخته می‌شود. "
         "هر PR که صفحه‌ای اضافه می‌کند، همان اسکریپت را به‌روز و دوباره اجرا می‌کند تا درصدها بالا برود.\n")
L.append("## خلاصه\n")
L.append("| بخش | تعداد | رابط دارد | درصد |\n|---|---|---|---|")
L.append(f"| توابع فرمول | {total} | {covered} | {pct(covered, total)} |")
L.append(f"| عملیات dataops | {ops_n} | {ops_n} (فقط از نوار کار، نه وابسته به محل) | {pct(ops_n, ops_n)} |")
L.append(f"| قابلیت‌های xlsx/موتور | {len(FEATURES)} | {yes} کامل + {part} ناقص | {pct(yes + part / 2, len(FEATURES))} |\n")
L.append("## ۱. توابع فرمول (بدون تایپ دستی فرمول در رابط)\n")
L.append("| دسته | تعداد | رابط دارد | نمونه‌ها |\n|---|---|---|---|")
for m, names in sorted(by.items(), key=lambda kv: -len(kv[1])):
    c = sum(1 for n in names if n in UI_FUNCS)
    L.append(f"| {CATS.get(m, m)} | {len(names)} | {c} | {' '.join(sorted(names)[:8])} … |")
L.append("\nدر حال حاضر فقط جمع خودکار (SUM, AVERAGE, COUNT, MAX, MIN) رابط دارد. هیچ انتخابگر تابع، راهنما یا تکمیل خودکار وجود ندارد.\n")
L.append("## ۲. عملیات dataops\n")
L.append("| عملیات | رابط امروز | راست‌کلیک وابسته به محل |\n|---|---|---|")
for k, v in OP_UI.items():
    L.append(f"| `{k}` | {v} | ✗ |")
L.append("\n## ۳. قابلیت‌های فایل و موتور\n")
L.append("| قابلیت | وضعیت | کجا / چه‌طور |\n|---|---|---|")
sym = {"yes": "✓ کامل", "partial": "◐ ناقص", "no": "✗ ندارد"}
for n, s, w in FEATURES:
    L.append(f"| {n} | {sym[s]} | {w} |")
L.append("\n## ۴. شکاف‌های API\n")
L.append("مسیرهای زیر در API هستند ولی رابط مستقیمی برای آن‌ها در وب نیست یا محدود است: "
         "`tables/{id}/to-sheet`، `jobs/{id}/compatibility` (فقط هنگام ورود)، `tools/{id}/versions`، "
         "`documents/{id}/charts/profile` (فقط داخل سازنده). این فهرست در مرحله‌ی بعد با grep خودکار تکمیل می‌شود.\n")
(root / "docs/ENGINE_UI_COVERAGE.md").write_text("\n".join(L), encoding="utf-8")
print("wrote", total, covered, ops_n, yes, part)
