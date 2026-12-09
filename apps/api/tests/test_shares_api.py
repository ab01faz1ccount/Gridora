"""Read-only share links: the owner makes and revokes them; whoever has the secret only reads."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from sqlalchemy import select, update

from gridora_api.db.models import ShareLinkRow

from .conftest import ScanningClient, Session, run_db
from .helpers import import_csv


def _anon(app: FastAPI) -> ScanningClient:
    """A client with no cookies and no CSRF token: someone who only has the link."""
    return ScanningClient(app, base_url="https://testserver", raise_server_exceptions=False)


def _doc(alice: Session) -> dict[str, str]:
    ws = alice.post("/api/v1/workspaces", json={"name": "ws"}).json()["data"]["id"]
    return import_csv(alice, ws, "x.csv", b"a,b\n1,2\n3,4\n")


def _share(alice: Session, doc: dict[str, str], **body: object) -> dict:
    r = alice.post(f"/api/v1/workbooks/{doc['wb']}/shares", json=body)
    assert r.status_code == 201, r.text
    return r.json()["data"]


def test_a_link_opens_the_workbook_read_only_without_signing_in(
    alice: Session, app: FastAPI
) -> None:
    doc = _doc(alice)
    made = _share(alice, doc)
    assert made["path"] == f"/s/{made['token']}" and len(made["token"]) >= 40
    anon = _anon(app)
    r = anon.get(f"/api/v1/shared/{made['token']}")
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert set(data) == {"name", "sheets"}  # nothing about the owner, the file or the workspace
    assert data["sheets"][0]["id"] == doc["sheet"]
    assert (
        r.headers["cache-control"] == "no-store" and r.headers["referrer-policy"] == "no-referrer"
    )
    assert "noindex" in r.headers["x-robots-tag"]
    cells = anon.get(
        f"/api/v1/shared/{made['token']}/sheets/{doc['sheet']}/cells",
        params={"r0": 0, "c0": 0, "rows": 5, "cols": 5},
    )
    assert cells.status_code == 200, cells.text
    assert (
        cells.json()["data"]["sheet_id"] == doc["sheet"] and len(cells.json()["data"]["cells"]) >= 4
    )


def test_the_link_cannot_change_or_reach_anything_else(alice: Session, app: FastAPI) -> None:
    doc = _doc(alice)
    token = _share(alice, doc)["token"]
    anon = _anon(app)
    assert anon.get(f"/api/v1/workbooks/{doc['wb']}").status_code == 401
    assert anon.put(f"/api/v1/shared/{token}/sheets/{doc['sheet']}/cells", json={}).status_code in (
        401,
        403,
        405,
    )
    assert anon.post(f"/api/v1/shared/{token}", json={}).status_code in (401, 403, 405)
    assert anon.delete(f"/api/v1/workbooks/{doc['wb']}/shares/{token}").status_code == 401
    assert anon.get(f"/api/v1/workbooks/{doc['wb']}/shares").status_code == 401
    cells = alice.get(
        f"/api/v1/workbooks/{doc['wb']}/sheets/{doc['sheet']}/cells",
        params={"r0": 0, "c0": 0, "rows": 3, "cols": 3},
    )
    assert cells.json()["data"]["cells"][0]["v"]["s"] == "a"  # untouched


def test_unknown_revoked_and_expired_links_all_answer_the_same_404(
    alice: Session, app: FastAPI
) -> None:
    doc = _doc(alice)
    revoked = _share(alice, doc)
    expiring = _share(alice, doc, expires_in_days=1)
    live = _share(alice, doc)
    anon = _anon(app)
    assert alice.delete(f"/api/v1/workbooks/{doc['wb']}/shares/{revoked['id']}").status_code == 200

    async def expire(db):  # type: ignore[no-untyped-def]
        await db.execute(
            update(ShareLinkRow)
            .where(ShareLinkRow.id == expiring["id"])
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await db.commit()

    run_db(expire)
    answers = [
        anon.get(f"/api/v1/shared/{t}")
        for t in (revoked["token"], expiring["token"], "no-such-secret", "x" * 300)
    ]
    assert {a.status_code for a in answers} == {404}
    assert len({a.json()["error"]["code"] for a in answers}) == 1
    assert anon.get(f"/api/v1/shared/{live['token']}").status_code == 200
    listed = alice.get(f"/api/v1/workbooks/{doc['wb']}/shares").json()["data"]
    assert [x["id"] for x in listed] == [
        live["id"]
    ]  # the revoked one is gone; the expired one is still listed
    assert "token" not in listed[0]


def test_only_a_hash_of_the_secret_is_stored(alice: Session) -> None:
    doc = _doc(alice)
    made = _share(alice, doc)

    async def rows(db):  # type: ignore[no-untyped-def]
        return (await db.execute(select(ShareLinkRow.token_hash))).scalars().all()

    hashes = run_db(rows)
    assert made["token"] not in hashes and all(len(h) == 64 for h in hashes)


def test_another_user_cannot_list_make_or_revoke_links(
    alice: Session, bob: Session, app: FastAPI
) -> None:
    doc = _doc(alice)
    made = _share(alice, doc)
    assert bob.get(f"/api/v1/workbooks/{doc['wb']}/shares").status_code == 404
    assert bob.post(f"/api/v1/workbooks/{doc['wb']}/shares", json={}).status_code == 404
    assert bob.delete(f"/api/v1/workbooks/{doc['wb']}/shares/{made['id']}").status_code == 404
    assert _anon(app).get(f"/api/v1/shared/{made['token']}").status_code == 200  # still alive


def test_limits_expiry_range_link_count_unknown_sheet_and_rate(
    alice: Session, app: FastAPI
) -> None:
    doc = _doc(alice)
    assert (
        alice.post(f"/api/v1/workbooks/{doc['wb']}/shares", json={"expires_in_days": 0}).status_code
        == 400
    )
    assert (
        alice.post(
            f"/api/v1/workbooks/{doc['wb']}/shares", json={"expires_in_days": 4000}
        ).status_code
        == 400
    )
    token = _share(alice, doc)["token"]
    for _ in range(19):
        _share(alice, doc)
    assert (
        alice.post(f"/api/v1/workbooks/{doc['wb']}/shares", json={}).status_code == 400
    )  # the 21st
    anon = _anon(app)
    assert (
        anon.get(
            f"/api/v1/shared/{token}/sheets/nope/cells",
            params={"r0": 0, "c0": 0, "rows": 1, "cols": 1},
        ).status_code
        == 404
    )
    assert (
        anon.get(
            f"/api/v1/shared/{token}/sheets/{doc['sheet']}/cells",
            params={"r0": 0, "c0": 0, "rows": 9999999, "cols": 1},
        ).status_code
        == 400
    )
    app.state.public_limiter._hits.clear()
    app.state.public_limiter.per_minute = 3
    codes = [anon.get(f"/api/v1/shared/{token}").status_code for _ in range(6)]
    assert codes[:2] == [200, 200] and 429 in codes
