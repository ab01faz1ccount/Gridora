import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { usePrefs } from "@/state/prefs";
import { FormatBar, isDateCode } from "./FormatBar";

beforeEach(() => usePrefs.setState({ digits: "latin", locale: "en" }));

describe("FormatBar", () => {
  it("toggles from the active cell's look", async () => {
    const onChange = vi.fn();
    render(<FormatBar look={{ id: 2, bold: true, italic: false, underline: false, strike: false, wrap: false, halign: "center" }} onChange={onChange} />);
    const bold = screen.getByRole("button", { name: "Bold" });
    expect(bold).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(bold);
    expect(onChange).toHaveBeenLastCalledWith({ bold: false });
    await userEvent.click(screen.getByRole("button", { name: "Italic" }));
    expect(onChange).toHaveBeenLastCalledWith({ italic: true });
    await userEvent.click(screen.getByRole("button", { name: "Centre" })); // pressing the active alignment clears it
    expect(onChange).toHaveBeenLastCalledWith({ halign: null });
    await userEvent.click(screen.getByRole("button", { name: "Align right" }));
    expect(onChange).toHaveBeenLastCalledWith({ halign: "right" });
  });

  it("offers a short safe font list and number formats", async () => {
    const onChange = vi.fn();
    render(<FormatBar look={undefined} onChange={onChange} />);
    await userEvent.selectOptions(screen.getByLabelText("Font"), "Vazirmatn");
    expect(onChange).toHaveBeenLastCalledWith({ font_name: "Vazirmatn" });
    await userEvent.selectOptions(screen.getByLabelText("Number format"), "0%");
    expect(onChange).toHaveBeenLastCalledWith({ number_format: "0%" });
    await userEvent.selectOptions(screen.getByLabelText("Number format"), "");
    expect(onChange).toHaveBeenLastCalledWith({ number_format: null });
    await userEvent.selectOptions(screen.getByLabelText("Font size"), "14");
    expect(onChange).toHaveBeenLastCalledWith({ font_size: 14 });
  });

  it("has a Text format, and a field for a custom format code", async () => {
    const onChange = vi.fn();
    render(<FormatBar look={undefined} onChange={onChange} />);
    await userEvent.selectOptions(screen.getByLabelText("Number format"), "@");
    expect(onChange).toHaveBeenLastCalledWith({ number_format: "@" });
    expect(screen.queryByLabelText("Custom format code")).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText("Number format"), "custom");
    const code = screen.getByLabelText("Custom format code");
    await userEvent.type(code, '#,##0 "USD"{Enter}');
    expect(onChange).toHaveBeenLastCalledWith({ number_format: '#,##0 "USD"' });
  });

  it("shows and lets you edit a custom code that came with the file", async () => {
    const onChange = vi.fn();
    render(<FormatBar look={{ id: 7, number_format: "000-0000", bold: false, italic: false, underline: false, strike: false, wrap: false }} onChange={onChange} />);
    const code = screen.getByLabelText("Custom format code");
    expect(code).toHaveValue("000-0000");
    await userEvent.clear(code);
    await userEvent.type(code, "00-000{Enter}");
    expect(onChange).toHaveBeenLastCalledWith({ number_format: "00-000" });
  });

  it("knows which formats are date formats", () => {
    for (const code of ["yyyy-mm-dd", "dd/mm/yyyy", "yyyy/mm/dd"]) expect(isDateCode(code)).toBe(true);
    for (const code of ["0.00", "@", "#,##0", "0%", "", null, undefined, "0.00 m"]) expect(isDateCode(code)).toBe(false);
  });
});
