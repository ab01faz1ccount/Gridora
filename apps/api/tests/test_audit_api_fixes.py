"""Regressions for the API findings of the code audit (section 3)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gridora_api import cli
from gridora_api.config import Settings
from gridora_api.db.models import AuthSession, JobRow, User
from gridora_api.services import housekeeping
from gridora_api.services.working_copies import WorkingCopies

from .conftest import PASSWORD, ScanningClient, Session, run_db
from .e2e_kit import NUM, STR, Doc, set_cell
from .helpers import import_csv


def _anon(app: FastAPI) -> ScanningClient:
    return ScanningClient(app, base_url="https://testserver", raise_server_exceptions=False)


def _count(model: type) -> int:
    async def go(db: AsyncSession) -> int:
        return (await db.execute(select(func.count()).select_from(model))).scalar_one()

    return run_db(go)


def test_a_share_link_hides_hidden_rows_columns_sheets_and_formulas(
    eapp: FastAPI, user: Session, kind: str
) -> None:
    d = Doc(user, kind, b"a,b,c\n1,x,3\n4,y,6\n")
    if kind == "stub":
        return
    base = f"/api/v1/workbooks/{d.wb}"
    assert d.edit([{"r": 1, "c": 0, "formula": "=C2+C2"}]).status_code == 200
    token = user.post(f"{base}/shares", json={}).json()["data"]["token"]
    spec = {
        "range": {"r0": 0, "c0": 0, "r1": 2, "c1": 2},
        "columns": {"1": {"keys": [["t:x", "x"]], "exclude": False}},
    }
    r = user.put(f"{base}/sheets/{d.sheet}/filter", json={"filter": spec})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["hidden"] == [[2, 2]]
    eapp.state.copies.drop(d.wb)  # the filter must hold for a freshly opened copy too
    anon = _anon(eapp)
    got = anon.get(
        f"/api/v1/shared/{token}/sheets/{d.sheet}/cells",
        params={"r0": 0, "c0": 0, "rows": 10, "cols": 10},
    )
    assert got.status_code == 200, got.text
    cells = got.json()["data"]["cells"]
    assert {c["r"] for c in cells} == {0, 1}  # row 2 is hidden
    assert all(not c.get("f") for c in cells) and "C2+C2" not in got.text
    seq = user.get(f"/api/v1/documents/{d.wb}/history").json()["data"][0]["seq"]
    ops = f"{base}/sheet-ops"
    r = user.post(ops, json={"base_seq": seq, "op": "add", "name": "secret"})
    assert r.status_code == 200, r.text
    sheets = user.get(base).json()["data"]["sheets"]
    other = next(x["id"] for x in sheets if x["name"] == "secret")
    body = {
        "base_seq": r.json()["data"]["history_entry"]["seq"],
        "op": "visible",
        "sheet_id": other,
        "visible": "hidden",
    }
    assert user.post(ops, json=body).status_code == 200
    seen = anon.get(f"/api/v1/shared/{token}").json()["data"]["sheets"]
    assert [x["id"] for x in seen] == [d.sheet]
    refused = anon.get(
        f"/api/v1/shared/{token}/sheets/{other}/cells",
        params={"r0": 0, "c0": 0, "rows": 5, "cols": 5},
    )
    assert refused.status_code == 404


def test_a_disabled_account_shares_nothing(alice: Session, app: FastAPI) -> None:
    ws = alice.post("/api/v1/workspaces", json={"name": "w"}).json()["data"]["id"]
    wb = import_csv(alice, ws, "x.csv", b"a\n1\n")["wb"]
    token = alice.post(f"/api/v1/workbooks/{wb}/shares", json={}).json()["data"]["token"]
    assert _anon(app).get(f"/api/v1/shared/{token}").status_code == 200
    asyncio.run(cli._set_active(app.state.settings, "alice", False))
    assert _anon(app).get(f"/api/v1/shared/{token}").status_code == 404
    assert alice.get("/api/v1/auth/me").status_code == 401


def test_resetting_a_password_signs_the_account_out(alice: Session, settings: Settings) -> None:
    assert _count(AuthSession) == 1
    asyncio.run(cli._reset_password(settings, "alice", PASSWORD + " new"))
    assert _count(AuthSession) == 0


def test_a_burst_of_wrong_passwords_cannot_pass_the_limit(
    client: ScanningClient, make_user: Callable[..., str]
) -> None:
    from concurrent.futures import ThreadPoolExecutor

    make_user("alice")

    def attempt(_: int) -> int:
        body = {"username": "alice", "password": "wrong password here"}
        return client.post("/api/v1/auth/login", json=body).status_code

    with ThreadPoolExecutor(12) as pool:
        codes = list(pool.map(attempt, range(12)))
    limit = client.app.state.settings.login_max_failures_per_user  # type: ignore[attr-defined]
    assert codes.count(401) == limit and codes.count(429) == 12 - limit


def test_a_pivot_never_writes_over_other_data(eapp: FastAPI, user: Session, kind: str) -> None:
    d = Doc(user, kind, b"city,n\nT,1\nS,4\n")
    if kind == "stub":
        return
    url = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/pivots"
    assert d.edit([set_cell(1, 5, STR("mine"))]).status_code == 200
    pv = {
        "id": "p1",
        "r0": 0,
        "c0": 0,
        "r1": 2,
        "c1": 1,
        "out_r": 0,
        "out_c": 5,
        "rows": [{"field": 0}],
        "values": [{"field": 1}],
    }
    assert user.put(url, json={"pivots": [pv]}).status_code == 200
    r = user.post(f"{url}/p1/refresh", json={"base_seq": 1})
    assert r.status_code == 400, r.text
    assert r.json()["error"]["details"][0]["code"] == "pivot.output_not_empty"
    assert d.cells()[(1, 5)]["s"] == "mine"
    assert d.edit([set_cell(1, 5, None)], base_seq=1).status_code == 200
    assert user.post(f"{url}/p1/refresh", json={"base_seq": 2}).status_code == 200
    assert d.edit([set_cell(1, 1, NUM(9))], base_seq=3).status_code == 200
    again = user.post(f"{url}/p1/refresh", json={"base_seq": 4})  # its own cells: fine
    assert again.status_code == 200, again.text


def test_an_old_copy_of_the_shapes_cannot_overwrite_a_newer_one(alice: Session) -> None:
    ws = alice.post("/api/v1/workspaces", json={"name": "w"}).json()["data"]["id"]
    ids = import_csv(alice, ws, "x.csv", b"a\n1\n")
    url = f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/shapes"
    rev = alice.get(url).json()["data"]["rev"]
    shape = {"id": "a", "kind": "rect", "r": 0, "c": 0}
    first = alice.put(url, json={"shapes": [shape], "base_rev": rev})
    assert first.status_code == 200, first.text
    stale = alice.put(url, json={"shapes": [], "base_rev": rev})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "version_conflict"
    assert len(alice.get(url).json()["data"]["shapes"]) == 1
    now = first.json()["data"]["rev"]
    assert alice.put(url, json={"shapes": [], "base_rev": now}).status_code == 200


def test_saved_versions_and_exports_count_against_storage(alice: Session, app: FastAPI) -> None:
    ws = alice.post("/api/v1/workspaces", json={"name": "w"}).json()["data"]["id"]
    ids = import_csv(alice, ws, "x.csv", b"a\n1\n")
    app.state.settings.user_storage_bytes = 4  # already full
    from .helpers import wait_job

    r = alice.post(
        f"/api/v1/workbooks/{ids['wb']}/export", json={"format": "csv", "sheet_id": ids["sheet"]}
    )
    job = wait_job(alice, r.json()["data"]["id"])
    assert job["status"] == "failed", job
    assert job["error"]["details"][0]["code"] == "quota.storage"


def test_old_sessions_and_jobs_are_cleared(alice: Session, app: FastAPI) -> None:
    async def age(db: AsyncSession) -> None:
        from datetime import UTC, datetime, timedelta

        owner = (await db.execute(select(User.id))).scalar_one()
        old = datetime.now(UTC) - timedelta(days=60)
        db.add(JobRow(owner_id=owner, kind="export", status="succeeded", finished_at=old))
        db.add(
            JobRow(owner_id=owner, kind="export", status="failed", finished_at=datetime.now(UTC))
        )
        for s in (await db.execute(select(AuthSession))).scalars():
            s.expires_at = old

    run_db(age)
    asyncio.run(housekeeping.purge(app.state.sessionmaker, app.state.settings))
    assert _count(JobRow) == 1 and _count(AuthSession) == 0


def test_visitors_are_closed_before_signed_in_users() -> None:
    closed: list[str] = []

    class Engine:
        def close(self, handle: str) -> None:
            closed.append(handle)

    copies = WorkingCopies(Engine(), 2)  # type: ignore[arg-type]
    copies.put("mine", "mine", None)  # type: ignore[arg-type]
    copies.put("v1", "v1", None, visitor=True)  # type: ignore[arg-type]
    copies.put("v2", "v2", None, visitor=True)  # type: ignore[arg-type]
    assert closed == ["v1"] and copies.is_open("mine") and copies.is_open("v2")
