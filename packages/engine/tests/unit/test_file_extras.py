"""Comments and external links an opened xlsx carries (contract 0.24.0): read for display only."""
from __future__ import annotations

from gridora_contracts import FileExtrasEngine
from support import HDR, NS, PKG_REL, R, read_parts, sheet_doc, write_zip, xlsx_parts

from gridora_engine import create_engine

CELLS = '<row r="1"><c r="A1"><v>1</v></c></row><row r="2"><c r="B2"><v>2</v></c></row>'
M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def book(tmp_path):
    parts = xlsx_parts()
    parts["xl/worksheets/sheet1.xml"] = sheet_doc(CELLS, '<legacyDrawing r:id="rId9"/>', ns=NS)
    parts["xl/comments1.xml"] = HDR + (
        f'<comments xmlns="{M}"><authors><author>Sara</author><author>Ali</author></authors><commentList>'
        '<comment ref="A1" authorId="1"><text><r><t>Check </t></r><r><t>this</t></r></text></comment>'
        '<comment ref="B2" authorId="0"><text><t>[Threaded comment] placeholder</t></text></comment>'
        "</commentList></comments>")
    parts["xl/threadedComments/threadedComment1.xml"] = HDR + (
        '<ThreadedComments xmlns="http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments">'
        '<threadedComment ref="B2" personId="{P1}"><text>Is this right?</text></threadedComment>'
        '<threadedComment ref="B2" personId="{P2}"><text>Yes</text></threadedComment></ThreadedComments>')
    parts["xl/persons/person.xml"] = HDR + (
        '<personList xmlns="http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments">'
        '<person displayName="Sara" id="{P1}"/><person displayName="Ali" id="{P2}"/></personList>')
    parts["xl/worksheets/_rels/sheet1.xml.rels"] = HDR + (
        f'<Relationships xmlns="{PKG_REL}">'
        f'<Relationship Id="rId9" Type="{R}/vmlDrawing" Target="../drawings/vml1.vml"/>'
        f'<Relationship Id="rId10" Type="{R}/comments" Target="../comments1.xml"/>'
        '<Relationship Id="rId11" Type="http://schemas.microsoft.com/office/2017/10/relationships/threadedComment" '
        'Target="../threadedComments/threadedComment1.xml"/></Relationships>')
    parts["xl/drawings/vml1.vml"] = "<xml/>"
    parts["xl/externalLinks/externalLink1.xml"] = HDR + f'<externalLink xmlns="{M}"><externalBook/></externalLink>'
    parts["xl/externalLinks/_rels/externalLink1.xml.rels"] = HDR + (
        f'<Relationships xmlns="{PKG_REL}"><Relationship Id="rId1" Type="{R}/externalLinkPath" '
        'Target="file:///C:/data/Budget.xlsx" TargetMode="External"/></Relationships>')
    parts["xl/_rels/workbook.xml.rels"] = parts["xl/_rels/workbook.xml.rels"].replace(
        "</Relationships>", f'<Relationship Id="rId99" Type="{R}/externalLink" Target="externalLinks/externalLink1.xml"/></Relationships>')
    path = write_zip(tmp_path / "x.xlsx", parts)
    eng = create_engine({})
    h, wb, _ = eng.import_xlsx(path)
    return eng, h, wb.sheets[0], path


def test_comments_and_links_are_read(tmp_path):
    eng, h, s, _ = book(tmp_path)
    assert isinstance(eng, FileExtrasEngine)
    x = eng.get_file_extras(h)
    got = [(c.sheet_id == s.id, c.r, c.c, c.author, c.text, c.threaded) for c in x.comments]
    assert got == [
        (True, 0, 0, "Ali", "Check this", False),
        (True, 1, 1, "Sara", "Is this right?\nAli: Yes", True),
    ]
    assert x.external_links == ["file:///C:/data/Budget.xlsx"]


def test_a_file_without_any_has_none_and_nothing_changes(tmp_path):
    eng, h, _s, path = book(tmp_path)
    before = read_parts(path)
    eng.get_file_extras(h)
    out = tmp_path / "o.xlsx"
    eng.export_xlsx(h, out)
    after = read_parts(out)
    for n in ("xl/comments1.xml", "xl/threadedComments/threadedComment1.xml", "xl/externalLinks/externalLink1.xml"):
        assert after[n] == before[n]
    plain = create_engine({})
    from support import make_xlsx
    h2, _w, _ = plain.import_xlsx(make_xlsx(tmp_path / "p.xlsx"))
    e = plain.get_file_extras(h2)
    assert e.comments == [] and e.external_links == []
