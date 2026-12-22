import { describe, expect, it } from "vitest";
import { normalizeFormula } from "./persianNames";

describe("Persian formulas", () => {
  it("turns Persian function names into the English ones", () => {
    expect(normalizeFormula("=جمع(A1:A3)")).toBe("=SUM(A1:A3)");
    expect(normalizeFormula("=اگر(A1>۵;جمع(B1:B3);میانگین(B1:B3))")).toBe("=IF(A1>5,SUM(B1:B3),AVERAGE(B1:B3))");
    expect(normalizeFormula("=جمع_شرطی(A1:A5,\">1\",B1:B5)")).toBe('=SUMIF(A1:A5,">1",B1:B5)');
    expect(normalizeFormula("=ناشناخته(A1)")).toBe("=ناشناخته(A1)"); // not a known name: left alone
    expect(normalizeFormula("=جمع‌ضرب(A1:A2,B1:B2)")).toBe("=SUMPRODUCT(A1:A2,B1:B2)");
  });
  it("accepts a half-space and Arabic letters in a name", () => {
    expect(normalizeFormula("=تعداد‌پر(A:A)")).toBe("=COUNTA(A:A)");
    expect(normalizeFormula("=ميانگين(A1:A2)")).toBe("=AVERAGE(A1:A2)");
  });
  it("turns Persian digits and separators into the ones the engine reads, outside text", () => {
    expect(normalizeFormula("=۱۲٫۵+۳")).toBe("=12.5+3");
    expect(normalizeFormula("=جمع(A1،A2)")).toBe("=SUM(A1,A2)");
  });
  it("reads ; as the argument separator, except between the rows of an array constant", () => {
    expect(normalizeFormula("=SUM(1;2)")).toBe("=SUM(1,2)");
    expect(normalizeFormula("=SUM({1,2;3,4})")).toBe("=SUM({1,2;3,4})");
    expect(normalizeFormula('=IF(A1;"a;b";2)')).toBe('=IF(A1,"a;b",2)');
  });
  it("never touches text or sheet names", () => {
    expect(normalizeFormula('=اگر(A1>0,"جمع(۱)","نه")')).toBe('=IF(A1>0,"جمع(۱)","نه")');
    expect(normalizeFormula("='جمع ۱'!A1+جمع(B1:B2)")).toBe("='جمع ۱'!A1+SUM(B1:B2)");
    expect(normalizeFormula('="a""b"&جمع(1)')).toBe('="a""b"&SUM(1)');
  });
  it("leaves English formulas as they are", () => {
    expect(normalizeFormula("=SUM(A1:A3)*2")).toBe("=SUM(A1:A3)*2");
    expect(normalizeFormula("=LET(x,1,x+1)")).toBe("=LET(x,1,x+1)");
  });
});
