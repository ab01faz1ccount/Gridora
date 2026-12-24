"""Borders (contract 0.20.0): read from the file, set by preset on a range, undo, written back."""
from __future__ import annotations

import re
import zipfile

import pytest
from gridora_contracts.models import Range, Window
from support import make_xlsx, sheet_doc

from gridora_engine import create_engine
from gridora_engine.errors import GridoraEngineError

STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>'
    '<border><left style="thin"><color rgb="FFFF0000"/></left><right/><top style="mediumDashed"><color auto="1"/></top>'
    '<bottom/><diagonal style="thin"><color auto="1"/></diagonal></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"/></cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'
)
ROWS = (
    '<row r="1"><c r="A1" s="1"><v>1</v></c><c r="B1"><v>2</v></c></row>'
    '<row r="2"><c r="A2"><v>3</v></c><c r="B2"><v>4</v></c></row>'
    '<row r="3"><c r="A3"><v>5</v></c><c r="B3"><v>6</v></c></row>'
)


def book(tmp_path):
    eng = create_engine({})
    h, wb, _ = eng.import_xlsx(make_xlsx(tmp_path / "b.xlsx", sheet_doc(ROWS, ""), xl__styles_xml=STYLES))
    # these tests read left/right as columns that run left to right (the mirrored case has its own test)
    eng._sheet(h, wb.sheets[0].id)[1].rtl = False
    return eng, h, wb.sheets[0]


def rng(s, r0, c0, r1, c1):
    return Range(sheet_id=s.id, r0=r0, c0=c0, r1=r1, c1=c1)


def look(eng, h, s, r, c):
    got = eng.get_cells(h, s.id, Window(row0=r, col0=c, rows=1, cols=1)).cells
    cell = next((x for x in got if (x.r, x.c) == (r, c)), None)
    sid = cell.s if cell and cell.s else 0
    return next(x for x in eng.get_styles(h, [sid]) if x.id == sid)


def edges(st):
    return {k: (getattr(st, f"border_{k}").style, getattr(st, f"border_{k}").color) if getattr(st, f"border_{k}") else None
            for k in ("left", "right", "top", "bottom")}


def test_the_files_borders_are_read(tmp_path):
    eng, h, s = book(tmp_path)
    assert edges(look(eng, h, s, 0, 0)) == {"left": ("thin", "#FF0000"), "right": None, "top": ("medium", None), "bottom": None}
    assert edges(look(eng, h, s, 0, 1)) == {"left": None, "right": None, "top": None, "bottom": None}


def test_outer_all_inside_and_none_presets_on_a_range(tmp_path):
    eng, h, s = book(tmp_path)
    eng.format_cells(h, rng(s, 1, 0, 2, 1), {"borders": {"preset": "outer", "style": "thick", "color": "#00aa00"}})
    g = ("thick", "#00AA00")
    assert edges(look(eng, h, s, 1, 0)) == {"left": g, "right": None, "top": g, "bottom": None}
    assert edges(look(eng, h, s, 2, 1)) == {"left": None, "right": g, "top": None, "bottom": g}
    eng.format_cells(h, rng(s, 1, 0, 2, 1), {"borders": {"preset": "all"}})
    assert all(v == ("thin", None) for v in edges(look(eng, h, s, 1, 1)).values())
    eng.format_cells(h, rng(s, 1, 0, 2, 1), {"borders": {"preset": "none"}})
    assert all(v is None for v in edges(look(eng, h, s, 2, 0)).values())
    eng.format_cells(h, rng(s, 1, 0, 2, 1), {"borders": {"preset": "inside", "style": "dotted"}})
    assert edges(look(eng, h, s, 1, 0)) == {"left": None, "right": ("dotted", None), "top": None, "bottom": ("dotted", None)}
    assert edges(look(eng, h, s, 2, 1)) == {"left": ("dotted", None), "right": None, "top": ("dotted", None), "bottom": None}


def test_a_border_and_another_format_in_one_change_and_bad_requests(tmp_path):
    eng, h, s = book(tmp_path)
    eng.format_cells(h, rng(s, 1, 0, 1, 0), {"bold": True, "borders": {"preset": "bottom"}})
    st = look(eng, h, s, 1, 0)
    assert st.bold and st.border_bottom and st.border_bottom.style == "thin"
    for bad in ({"preset": "diagonal"}, {"preset": "all", "style": "wavy"}):
        with pytest.raises(GridoraEngineError):
            eng.format_cells(h, rng(s, 1, 0, 1, 0), {"borders": bad})


def test_export_keeps_the_files_border_and_adds_new_ones_then_reads_back(tmp_path):
    eng, h, s = book(tmp_path)
    eng.format_cells(h, rng(s, 0, 0, 0, 0), {"borders": {"preset": "bottom", "style": "double", "color": "#112233"}})
    eng.format_cells(h, rng(s, 1, 0, 2, 1), {"borders": {"preset": "outer"}})
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    with zipfile.ZipFile(out) as z:
        st = z.read("xl/styles.xml").decode()
    assert re.search(r'<borders count="(\d+)"', st).group(1) == str(len(re.findall(r"<border>", st)))
    first = st[st.index("<borders"):st.index("</borders>")]
    assert first.count("<border>") >= 4
    assert 'diagonal style="thin"' in first and 'style="mediumDashed"' in first          # the file's own border, untouched
    assert 'style="double"><color rgb="FF112233"/>' in first
    back = create_engine({})
    hb, wb, _ = back.import_xlsx(out)
    s2 = wb.sheets[0]
    got = edges(look(back, hb, s2, 0, 0))
    assert got["left"] == ("thin", "#FF0000") and got["bottom"] == ("double", "#112233")
    assert edges(look(back, hb, s2, 2, 1))["right"] == ("thin", None)


def test_undo_gives_the_old_look_back(tmp_path):
    eng, h, s = book(tmp_path)
    delta = eng.format_cells(h, rng(s, 1, 0, 1, 1), {"borders": {"preset": "all"}})
    assert delta.styles and all(x.border_left is not None for x in delta.styles)
    eng.apply_delta(h, delta, inverse=True)
    assert all(v is None for v in edges(look(eng, h, s, 1, 0)).values())
    eng.apply_delta(h, delta, inverse=False)
    assert edges(look(eng, h, s, 1, 0))["top"] == ("thin", None)


def test_in_a_right_to_left_sheet_left_and_right_mean_the_sides_of_the_screen(tmp_path):
    head = '<sheetViews><sheetView rightToLeft="1" workbookViewId="0"/></sheetViews>'
    eng = create_engine({})
    h, wb, _ = eng.import_xlsx(make_xlsx(tmp_path / "r.xlsx", sheet_doc(ROWS, "", head=head), xl__styles_xml=STYLES))
    s = wb.sheets[0]
    assert s.rtl
    eng.format_cells(h, rng(s, 1, 0, 2, 1), {"borders": {"preset": "outer", "style": "thick", "color": "#00aa00"}})
    g = ("thick", "#00AA00")
    # column A (index 0) is on the screen's RIGHT: its outer edge is its right side
    assert edges(look(eng, h, s, 1, 0)) == {"left": None, "right": g, "top": g, "bottom": None}
    assert edges(look(eng, h, s, 2, 1)) == {"left": g, "right": None, "top": None, "bottom": g}
