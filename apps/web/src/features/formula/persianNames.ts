// Formulas typed with Persian function names: =جمع(A1:A3) is stored as =SUM(A1:A3). The file, the engine and
// Excel only ever see the English names; this is a typing convenience, applied when a cell is committed.

/** Persian name -> English name. Words are joined with "_" (a half-space also works when typing). */
export const PERSIAN_FUNCTIONS: Readonly<Record<string, string>> = {
  جمع: "SUM", میانگین: "AVERAGE", بیشترین: "MAX", کمترین: "MIN", تعداد: "COUNT", تعداد_پر: "COUNTA",
  اگر: "IF", و: "AND", یا: "OR", نه: "NOT", اگر_خطا: "IFERROR", اگر_نبود: "IFNA", اگرها: "IFS", انتخاب: "CHOOSE",
  جمع_شرطی: "SUMIF", جمع_شرطی_چندگانه: "SUMIFS", تعداد_شرطی: "COUNTIF", تعداد_شرطی_چندگانه: "COUNTIFS",
  میانگین_شرطی: "AVERAGEIF", جمع_ضرب: "SUMPRODUCT", حاصل_ضرب: "PRODUCT",
  جستجوی_عمودی: "VLOOKUP", جستجوی_افقی: "HLOOKUP", جستجو: "XLOOKUP", تطابق: "MATCH", اندیس: "INDEX",
  گرد: "ROUND", گرد_بالا: "ROUNDUP", گرد_پایین: "ROUNDDOWN", قدر_مطلق: "ABS", باقیمانده: "MOD", توان: "POWER",
  جذر: "SQRT", صحیح: "INT", علامت: "SIGN", سقف: "CEILING", کف: "FLOOR", پی: "PI", لگاریتم: "LOG", طبیعی: "LN",
  نمایی: "EXP", عدد_تصادفی: "RAND", تصادفی_بین: "RANDBETWEEN",
  امروز: "TODAY", اکنون: "NOW", سال: "YEAR", ماه: "MONTH", روز: "DAY", تاریخ: "DATE", ساعت: "HOUR",
  دقیقه: "MINUTE", ثانیه: "SECOND", روز_هفته: "WEEKDAY", شماره_هفته: "WEEKNUM", تفاضل_تاریخ: "DATEDIF",
  روزهای_کاری: "NETWORKDAYS", تاریخ_ماه: "EDATE", پایان_ماه: "EOMONTH",
  طول: "LEN", چپ: "LEFT", راست: "RIGHT", میانه_متن: "MID", بریده: "TRIM", بزرگ: "UPPER", کوچک: "LOWER",
  جایگزین: "SUBSTITUTE", پیوند: "CONCAT", ادغام_متن: "TEXTJOIN", متن: "TEXT", مقدار: "VALUE", پیدا: "FIND",
  جستجو_متن: "SEARCH", تکرار: "REPT",
  خالی_است: "ISBLANK", عدد_است: "ISNUMBER", متن_است: "ISTEXT", خطا_است: "ISERROR",
  رتبه: "RANK", میانه: "MEDIAN", نما: "MODE", انحراف_معیار: "STDEV", واریانس: "VAR", بزرگترین: "LARGE",
  کوچکترین: "SMALL", همبستگی: "CORREL", شیب: "SLOPE", پیش_بینی: "FORECAST", روند: "TREND",
  یکتا: "UNIQUE", مرتب_سازی: "SORT", فیلتر: "FILTER", سطر: "ROW", ستون: "COLUMN", سطرها: "ROWS", ستون_ها: "COLUMNS",
  جابجایی: "TRANSPOSE", ضرب_ماتریس: "MMULT", معکوس_ماتریس: "MINVERSE",
  پرداخت: "PMT", ارزش_فعلی: "PV", ارزش_آتی: "FV", نرخ: "RATE", تعداد_دوره: "NPER", خالص_ارزش_فعلی: "NPV",
  نرخ_بازده_داخلی: "IRR",
};

const DIGITS: Record<string, string> = {};
"۰۱۲۳۴۵۶۷۸۹".split("").forEach((d, i) => { DIGITS[d] = String(i); });
"٠١٢٣٤٥٦٧٨٩".split("").forEach((d, i) => { DIGITS[d] = String(i); });

const key = (w: string): string =>
  w.replace(/[\u200c\u200f\u200e]/g, "_").replace(/ي/g, "ی").replace(/ك/g, "ک").replace(/_+/g, "_");

const WORD = /[\p{L}\u200c_][\p{L}\p{N}\u200c_.]*/uy;

/** The formula with Persian function names, digits and separators turned into the ones the engine reads.
 *  Text inside "..." and sheet names inside '...' are never touched. */
export function normalizeFormula(text: string): string {
  let out = "";
  let i = 0;
  let braces = 0; // inside {…} a ";" separates rows of an array constant and stays
  while (i < text.length) {
    const ch = text[i] ?? "";
    if (ch === '"' || ch === "'") {
      let j = i + 1;
      while (j < text.length) {
        if (text[j] === ch) {
          if (text[j + 1] === ch) { j += 2; continue; }
          break;
        }
        j += 1;
      }
      out += text.slice(i, j + 1);
      i = j + 1;
      continue;
    }
    if (ch in DIGITS) { out += DIGITS[ch]; i += 1; continue; }
    if (ch === "٫") { out += "."; i += 1; continue; }
    if (ch === "،") { out += ","; i += 1; continue; }
    if (ch === "{") braces += 1;
    if (ch === "}") braces = Math.max(0, braces - 1);
    if (ch === "؛" || (ch === ";" && braces === 0)) { out += braces ? ";" : ","; i += 1; continue; }
    WORD.lastIndex = i;
    const m = WORD.exec(text);
    if (m) {
      const word = m[0];
      const next = text.slice(i + word.length).trimStart()[0];
      const en = next === "(" ? PERSIAN_FUNCTIONS[key(word)] : undefined;
      out += en ?? word;
      i += word.length;
      continue;
    }
    out += ch;
    i += 1;
  }
  return out;
}
