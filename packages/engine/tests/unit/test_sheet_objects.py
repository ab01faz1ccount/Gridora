"""Charts and pivot tables inside an opened xlsx (contract 0.22.0): read for display, never changed in the file."""
from __future__ import annotations

import pytest
from gridora_contracts import SheetObjectEngine
from gridora_contracts.models import CellEdit, NumValue
from support import HDR, NS, PKG_REL, R, make_xlsx, read_parts, sheet_doc, write_zip, xlsx_parts

from gridora_engine import create_engine
from gridora_engine.errors import GridoraEngineError

XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"

ROWS = (
    '<row r="1"><c r="A1" t="inlineStr"><is><t>Month</t></is></c><c r="B1" t="inlineStr"><is><t>Sales</t></is></c>'
    '<c r="C1" t="inlineStr"><is><t>Cost</t></is></c></row>'
    '<row r="2"><c r="A2" t="inlineStr"><is><t>Jan</t></is></c><c r="B2"><v>10</v></c><c r="C2"><v>4</v></c></row>'
    '<row r="3"><c r="A3" t="inlineStr"><is><t>Feb</t></is></c><c r="B3"><v>20</v></c><c r="C3"><v>5</v></c></row>'
    '<row r="4"><c r="A4" t="inlineStr"><is><t>Mar</t></is></c><c r="B4"><v>30</v></c><c r="C4"><v>6</v></c></row>'
)


def ser(idx: int, name_ref: str, cat: str, val: str) -> str:
    return (f'<c:ser><c:idx val="{idx}"/><c:order val="{idx}"/><c:tx><c:strRef><c:f>{name_ref}</c:f></c:strRef></c:tx>'
            f'<c:cat><c:strRef><c:f>{cat}</c:f></c:strRef></c:cat><c:val><c:numRef><c:f>{val}</c:f>'
            '<c:numCache><c:ptCount val="3"/><c:pt idx="0"><c:v>1</c:v></c:pt><c:pt idx="1"><c:v>2</c:v></c:pt>'
            '<c:pt idx="2"><c:v>3</c:v></c:pt></c:numCache></c:numRef></c:val></c:ser>')


def chart_xml(plot: str, series: str, extra: str = "", title: str = "Sales by month") -> str:
    return HDR + (
        f'<c:chartSpace xmlns:c="{C}" xmlns:a="{A}"><c:chart><c:title><c:tx><c:rich><a:bodyPr/><a:p><a:r><a:t>{title}</a:t></a:r></a:p>'
        f'</c:rich></c:tx></c:title><c:plotArea>{plot.format(series=series, extra=extra)}'
        '<c:catAx><c:axId val="1"/><c:title><c:tx><c:rich><a:p><a:r><a:t>Months</a:t></a:r></a:p></c:rich></c:tx></c:title></c:catAx>'
        '<c:valAx><c:axId val="2"/><c:title><c:tx><c:rich><a:p><a:r><a:t>Amount</a:t></a:r></a:p></c:rich></c:tx></c:title></c:valAx>'
        '</c:plotArea><c:legend><c:legendPos val="r"/></c:legend></c:chart></c:chartSpace>')


BAR = '<c:barChart><c:barDir val="col"/><c:grouping val="{extra}"/>{series}<c:axId val="1"/><c:axId val="2"/></c:barChart>'
PIVOT = HDR + (
    '<pivotTableDefinition xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" name="PivotSales" cacheId="1">'
    '<location ref="H3:I6" firstHeaderRow="1" firstDataRow="1" firstDataCol="1"/><pivotFields count="3"><pivotField axis="axisRow"/>'
    '<pivotField dataField="1"/><pivotField/></pivotFields><rowFields count="1"><field x="0"/></rowFields>'
    '<dataFields count="1"><dataField name="Sum of Sales" fld="1" baseField="0" baseItem="0"/></dataFields></pivotTableDefinition>')
CACHE = HDR + (
    '<pivotCacheDefinition xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><cacheSource type="worksheet">'
    '<worksheetSource ref="A1:C4" sheet="Sheet1"/></cacheSource><cacheFields count="3"><cacheField name="Month"/>'
    '<cacheField name="Sales"/><cacheField name="Cost"/></cacheFields></pivotCacheDefinition>')


def book(tmp_path, charts: dict[str, str] | None = None, anchors: str | None = None, pivot: bool = False):
    parts = xlsx_parts()
    parts["xl/worksheets/sheet1.xml"] = sheet_doc(ROWS, '<drawing r:id="rId1"/>' + ('<pivotTable r:id="rId2"/>' if False else ""), ns=NS)
    charts = charts or {"xl/charts/chart1.xml": chart_xml(BAR, ser(0, "Sheet1!$B$1", "Sheet1!$A$2:$A$4", "Sheet1!$B$2:$B$4"), "clustered")}
    names = list(charts)
    anchors = anchors or (
        f'<xdr:twoCellAnchor><xdr:from><xdr:col>4</xdr:col><xdr:colOff>9525</xdr:colOff><xdr:row>1</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
        '<xdr:to><xdr:col>10</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>16</xdr:row><xdr:rowOff>19050</xdr:rowOff></xdr:to>'
        '<xdr:graphicFrame macro=""><xdr:nvGraphicFramePr><xdr:cNvPr id="2" name="Chart 1"/><xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr>'
        f'<xdr:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm><a:graphic><a:graphicData uri="{C}"><c:chart xmlns:c="{C}" '
        f'xmlns:r="{R}" r:id="rId1"/></a:graphicData></a:graphic></xdr:graphicFrame><xdr:clientData/></xdr:twoCellAnchor>')
    parts["xl/drawings/drawing1.xml"] = HDR + f'<xdr:wsDr xmlns:xdr="{XDR}" xmlns:a="{A}">{anchors}</xdr:wsDr>'
    parts["xl/drawings/_rels/drawing1.xml.rels"] = HDR + f'<Relationships xmlns="{PKG_REL}">' + "".join(
        f'<Relationship Id="rId{i + 1}" Type="{R}/chart" Target="../charts/{n.rsplit("/", 1)[1]}"/>' for i, n in enumerate(names)) + "</Relationships>"
    rel = f'<Relationship Id="rId1" Type="{R}/drawing" Target="../drawings/drawing1.xml"/>'
    ov = '<Override PartName="/xl/drawings/drawing1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>'
    for n, x in charts.items():
        parts[n] = x
        ov += f'<Override PartName="/{n}" ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/>'
    if pivot:
        parts["xl/worksheets/sheet1.xml"] = sheet_doc(ROWS, '<drawing r:id="rId1"/>', ns=NS)
        parts["xl/pivotTables/pivotTable1.xml"] = PIVOT
        parts["xl/pivotCache/pivotCacheDefinition1.xml"] = CACHE
        parts["xl/pivotTables/_rels/pivotTable1.xml.rels"] = HDR + (
            f'<Relationships xmlns="{PKG_REL}"><Relationship Id="rId1" Type="{R}/pivotCacheDefinition" Target="../pivotCache/pivotCacheDefinition1.xml"/></Relationships>')
        rel += f'<Relationship Id="rId2" Type="{R}/pivotTable" Target="../pivotTables/pivotTable1.xml"/>'
    parts["xl/worksheets/_rels/sheet1.xml.rels"] = HDR + f'<Relationships xmlns="{PKG_REL}">{rel}</Relationships>'
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace("</Types>", ov + "</Types>")
    path = write_zip(tmp_path / "o.xlsx", parts)
    eng = create_engine({})
    h, wb, _ = eng.import_xlsx(path)
    return eng, h, wb.sheets[0], path


def test_a_column_chart_is_read_with_its_place_title_and_live_values(tmp_path):
    eng, h, s, _ = book(tmp_path)
    assert isinstance(eng, SheetObjectEngine)
    objs = eng.get_sheet_objects(h, s.id)
    assert len(objs.charts) == 1 and not objs.pivots
    c = objs.charts[0]
    assert (c.type, c.title, c.horizontal, c.stack, c.legend) == ("bar", "Sales by month", False, "none", True)
    assert c.name == "Chart 1" and c.axis_titles == {"x": "Months", "y": "Amount"}
    a = c.anchor
    assert (a.r0, a.c0, a.dx0, a.r1, a.c1, a.dy1) == (1, 4, 1.0, 16, 10, 2.0)
    assert c.series[0].name == "Sales" and c.series[0].categories == ["Jan", "Feb", "Mar"]
    assert c.series[0].values == [10, 20, 30]  # the cells, not the (different) values cached in the file
    assert c.warnings == []
    assert c.source is not None and c.source.value_cols == [1] and c.source.category_col == 0
    assert (c.source.range.r0, c.source.range.c0, c.source.range.r1, c.source.range.c1) == (0, 0, 3, 1)


def test_an_edit_of_the_cells_changes_what_the_chart_shows(tmp_path):
    eng, h, s, _ = book(tmp_path)
    eng.apply_cell_edits(h, s.id, [CellEdit(r=1, c=1, value=NumValue(n=99))])
    assert eng.get_sheet_objects(h, s.id).charts[0].series[0].values == [99, 20, 30]


def test_stacked_horizontal_two_series_chart(tmp_path):
    two = (ser(0, "Sheet1!$B$1", "Sheet1!$A$2:$A$4", "Sheet1!$B$2:$B$4") + ser(1, "Sheet1!$C$1", "Sheet1!$A$2:$A$4", "Sheet1!$C$2:$C$4"))
    plot = BAR.replace('val="col"', 'val="bar"')
    eng, h, s, _ = book(tmp_path, {"xl/charts/chart1.xml": chart_xml(plot, two, "stacked")})
    c = eng.get_sheet_objects(h, s.id).charts[0]
    assert (c.horizontal, c.stack) == (True, "stacked")
    assert [x.name for x in c.series] == ["Sales", "Cost"]
    assert c.source is not None and c.source.value_cols == [1, 2]


def test_a_chart_over_a_missing_sheet_falls_back_to_the_values_in_the_file(tmp_path):
    s1 = ser(0, "Gone!$B$1", "Gone!$A$2:$A$4", "Gone!$B$2:$B$4")
    eng, h, s, _ = book(tmp_path, {"xl/charts/chart1.xml": chart_xml(BAR, s1, "clustered")})
    c = eng.get_sheet_objects(h, s.id).charts[0]
    assert c.series[0].values == [1, 2, 3] and "cached_values" in c.warnings and c.source is None


def test_unsupported_shapes_are_marked_not_hidden(tmp_path):
    pie3 = '<c:pie3DChart><c:varyColors val="1"/>{series}</c:pie3DChart>'
    eng, h, s, _ = book(tmp_path, {"xl/charts/chart1.xml": chart_xml(pie3, ser(0, "Sheet1!$B$1", "Sheet1!$A$2:$A$4", "Sheet1!$B$2:$B$4"))})
    c = eng.get_sheet_objects(h, s.id).charts[0]
    assert c.type == "pie" and "three_d" in c.warnings and c.source is None
    radar = '<c:radarChart>{series}</c:radarChart>'
    eng, h, s, _ = book(tmp_path, {"xl/charts/chart1.xml": chart_xml(radar, ser(0, "Sheet1!$B$1", "Sheet1!$A$2:$A$4", "Sheet1!$B$2:$B$4"))})
    assert eng.get_sheet_objects(h, s.id).charts[0].type == "other"


def test_a_chart_over_rows_cannot_be_converted(tmp_path):
    s1 = ser(0, "Sheet1!$A$2", "Sheet1!$B$1:$C$1", "Sheet1!$B$2:$C$2")
    eng, h, s, _ = book(tmp_path, {"xl/charts/chart1.xml": chart_xml(BAR, s1, "clustered")})
    c = eng.get_sheet_objects(h, s.id).charts[0]
    assert c.source is None and "rows_orientation" in c.warnings and c.series[0].values == [10, 4]


def test_a_one_cell_anchor_gives_the_size_in_pixels(tmp_path):
    one = ('<xdr:oneCellAnchor><xdr:from><xdr:col>2</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>5</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
           '<xdr:ext cx="4762500" cy="2857500"/><xdr:graphicFrame macro=""><xdr:nvGraphicFramePr><xdr:cNvPr id="2" name="C"/><xdr:cNvGraphicFramePr/>'
           f'</xdr:nvGraphicFramePr><xdr:xfrm><a:off x="0" y="0"/><a:ext cx="1" cy="1"/></xdr:xfrm><a:graphic><a:graphicData uri="{C}">'
           f'<c:chart xmlns:c="{C}" xmlns:r="{R}" r:id="rId1"/></a:graphicData></a:graphic></xdr:graphicFrame><xdr:clientData/></xdr:oneCellAnchor>')
    eng, h, s, _ = book(tmp_path, anchors=one)
    a = eng.get_sheet_objects(h, s.id).charts[0].anchor
    assert (a.r0, a.c0, a.w, a.h, a.r1) == (5, 2, 500.0, 300.0, None)


def test_a_pivot_table_is_described_with_its_source(tmp_path):
    eng, h, s, _ = book(tmp_path, pivot=True)
    p = eng.get_sheet_objects(h, s.id).pivots
    assert len(p) == 1
    x = p[0]
    assert (x.name, x.rows, x.cols, x.filters) == ("PivotSales", ["Month"], [], [])
    assert [(v.field, v.func, v.name) for v in x.values] == [("Sales", "sum", "Sum of Sales")]
    assert (x.location.r0, x.location.c0, x.location.r1, x.location.c1) == (2, 7, 5, 8)
    assert (x.source_sheet, x.source_ref, x.warnings) == ("Sheet1", "A1:C4", [])


def test_reading_the_objects_never_changes_the_file(tmp_path):
    eng, h, s, path = book(tmp_path, pivot=True)
    before = read_parts(path)
    eng.get_sheet_objects(h, s.id)
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    after = read_parts(out)
    for name in ("xl/charts/chart1.xml", "xl/drawings/drawing1.xml", "xl/pivotTables/pivotTable1.xml", "xl/pivotCache/pivotCacheDefinition1.xml"):
        assert after[name] == before[name]


def test_a_workbook_without_a_package_or_drawing_has_no_objects(tmp_path):
    eng = create_engine({})
    h, wb, _ = eng.import_xlsx(make_xlsx(tmp_path / "p.xlsx"))
    o = eng.get_sheet_objects(h, wb.sheets[0].id)
    assert o.charts == [] and o.pivots == []
    with pytest.raises(GridoraEngineError):
        eng.get_sheet_objects(h, "nope")
