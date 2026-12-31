"""Price from a product page: the price, the unit (toman to rial), and the cell with its link."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from fastapi import FastAPI

from gridora_api.services.price_scrape import (
    PriceError,
    check_url,
    fetch_html,
    find_price,
    parse_amount,
    to_rial,
)

from .conftest import Session
from .e2e_kit import Doc

JSON_LD = """<html><script type="application/ld+json">
{"@type":"Product","offers":{"@type":"Offer","price":"1250000","priceCurrency":"IRR"}}</script></html>"""
TOMAN_PAGE = """<html><body><del class="price">۲٬۰۰۰٬۰۰۰ تومان</del>
<span class="price">۱٬۵۰۰٬۰۰۰ تومان</span></body></html>"""
NO_UNIT = '<html><meta property="product:price:amount" content="900000"></html>'


def test_amounts_and_units() -> None:
    assert parse_amount("۱٬۲۵۰٬۰۰۰ تومان") == 1250000
    assert parse_amount("1,250,000") == 1250000
    assert parse_amount("بدون عدد") is None


def test_json_ld_in_rial_is_kept() -> None:
    f = find_price(JSON_LD)
    assert (f.amount, f.unit, f.source) == (1250000, "rial", "json-ld")
    assert to_rial(f, None) == 1250000


def test_toman_gets_a_zero_and_the_old_price_is_skipped() -> None:
    f = find_price(TOMAN_PAGE)
    assert f.amount == 1500000 and f.unit == "toman"
    assert to_rial(f, None) == 15_000_000


def test_unknown_unit_needs_the_persons_answer() -> None:
    f = find_price(NO_UNIT)
    with pytest.raises(PriceError) as e:
        to_rial(f, None)
    assert e.value.code == "price.unit_unknown"
    assert to_rial(f, "toman") == 9_000_000


def test_no_price_on_the_page() -> None:
    with pytest.raises(PriceError):
        find_price("<html><body>nothing</body></html>")


def test_links_to_the_servers_own_network_are_refused() -> None:
    for bad in (
        "http://127.0.0.1/x",
        "http://localhost/x",
        "http://169.254.169.254/",
        "ftp://a.com/x",
        "http://10.0.0.5/",
    ):
        with pytest.raises(PriceError):
            check_url(bad)


PAGES = {"/a": TOMAN_PAGE, "/b": JSON_LD}


def _handler(request: httpx.Request) -> httpx.Response:
    page = PAGES.get(request.url.path)
    return httpx.Response(200, text=page) if page else httpx.Response(404)


def _setup(eapp: FastAPI) -> None:
    eapp.state.price_client = lambda: httpx.AsyncClient(transport=httpx.MockTransport(_handler))
    eapp.state.price_resolve = False


def _url(d: Doc, tail: str = "") -> str:
    return f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/price-links{tail}"


def test_add_refresh_and_remove_a_price_link(eapp: FastAPI, user: Session, kind: str) -> None:
    d = Doc(user, kind, b"Item,Price\nTea,\nRice,\n")
    if kind == "stub":
        return
    _setup(eapp)
    r = user.put(_url(d), json={"base_seq": 0, "r": 1, "c": 1, "url": "https://shop.example/a"})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["link"]["price"] == 15_000_000
    assert d.cells()[(1, 1)]["n"] == 15_000_000  # the cell holds the number (rial)
    seq = r.json()["data"]["result"]["history_entry"]["seq"]
    assert user.get(_url(d)).json()["data"]["links"][0]["url"] == "https://shop.example/a"

    r = user.put(_url(d), json={"base_seq": seq, "r": 2, "c": 1, "url": "https://shop.example/b"})
    assert r.status_code == 200, r.text
    seq = r.json()["data"]["result"]["history_entry"]["seq"]

    r = user.post(_url(d, "/refresh"), json={"base_seq": seq})
    assert r.status_code == 200, r.text
    items = r.json()["data"]["items"]
    assert [i["ok"] for i in items] == [True, True]

    r = user.delete(_url(d) + "?r=1&c=1")
    assert [x["r"] for x in r.json()["data"]["links"]] == [2]
    assert d.cells()[(1, 1)]["n"] == 15_000_000  # the price stays


def test_a_page_without_a_unit_asks_and_a_bad_page_says_why(
    eapp: FastAPI, user: Session, kind: str
) -> None:
    d = Doc(user, kind, b"Item,Price\nTea,\n")
    if kind == "stub":
        return
    PAGES["/c"] = NO_UNIT
    _setup(eapp)
    body = {"base_seq": 0, "r": 1, "c": 1, "url": "https://shop.example/c"}
    r = user.put(_url(d), json=body)
    assert r.status_code == 400
    assert r.json()["error"]["details"][0]["code"] == "price.unit_unknown"
    assert r.json()["error"]["details"][0]["message"] == "900000"
    assert (
        user.put(_url(d), json={**body, "unit": "toman"}).json()["data"]["link"]["price"]
        == 9_000_000
    )
    gone = user.put(_url(d), json={**body, "url": "https://shop.example/zzz"})
    assert gone.json()["error"]["details"][0]["code"] == "price.page_error"
    private = user.put(_url(d), json={**body, "url": "http://127.0.0.1/a"})
    assert private.status_code == 400


def test_links_follow_inserted_and_deleted_rows() -> None:
    from types import SimpleNamespace

    from gridora_api.services.price_links import links_of, shift

    link = {"sheet_id": "s", "r": 5, "c": 1, "url": "https://x.example/p"}
    row = SimpleNamespace(meta_json={"price_links": [dict(link), {**link, "r": 1}]})
    shift(row, "s", "row", "insert", 3, 2, undo=False)  # type: ignore[arg-type]
    assert sorted(x["r"] for x in links_of(row)) == [1, 7]  # type: ignore[arg-type]
    shift(row, "s", "row", "insert", 3, 2, undo=True)  # undo of the insert
    assert sorted(x["r"] for x in links_of(row)) == [1, 5]  # type: ignore[arg-type]
    shift(row, "s", "row", "delete", 5, 1, undo=False)  # the linked row is deleted: its link goes
    assert [x["r"] for x in links_of(row)] == [1]  # type: ignore[arg-type]


def test_unresolvable_name_is_not_called_internal(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    from gridora_api.services.price_scrape import check_url

    def boom(*a: object, **k: object) -> None:
        raise socket.gaierror("no dns")

    monkeypatch.setattr(socket, "getaddrinfo", boom)
    with pytest.raises(PriceError) as e:
        check_url("https://www.example.com/p")
    assert e.value.code == "price.dns_failed"


def test_fake_address_needs_the_operators_allow_list(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    from gridora_api.services.price_scrape import check_url

    fake = [(socket.AF_INET, 0, 0, "", ("198.18.0.7", 0))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: fake)
    with pytest.raises(PriceError) as e:
        check_url("https://www.example.com/p")
    assert e.value.code == "price.blocked_host"
    monkeypatch.setenv("GRIDORA_PRICE_ALLOW_NETS", "198.18.0.0/15")
    assert check_url("https://www.example.com/p").startswith("https://")
    with pytest.raises(PriceError):  # loopback is never allowed unless listed
        check_url("http://127.0.0.1/")


def _public_dns(monkeypatch: pytest.MonkeyPatch, *ips: str) -> None:
    import socket

    from gridora_api.services import price_scrape

    found = [(socket.AF_INET, 0, 0, "", (ip, 0)) for ip in ips]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: found)
    monkeypatch.setattr(price_scrape, "BACKOFF_S", (0.0,))
    monkeypatch.delenv("GRIDORA_PRICE_PROXY", raising=False)


def _fetch(handler: object, url: str = "https://shop.example/a", **kw: float) -> str:
    async def go() -> str:
        transport = httpx.MockTransport(handler)  # type: ignore[arg-type]
        async with httpx.AsyncClient(transport=transport) as client:
            return await fetch_html(url, client, **kw)

    return asyncio.run(go())


def test_the_checked_address_is_the_one_connected_to(monkeypatch: pytest.MonkeyPatch) -> None:
    _public_dns(monkeypatch, "93.184.216.34")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text="page")

    assert _fetch(handler) == "page"
    assert seen[0].url.host == "93.184.216.34"
    assert seen[0].headers["host"] == "shop.example"
    assert seen[0].extensions["sni_hostname"] == "shop.example"


def test_a_bad_line_is_retried_on_the_next_address(monkeypatch: pytest.MonkeyPatch) -> None:
    _public_dns(monkeypatch, "93.184.216.34", "93.184.216.35")
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if len(seen) == 1:
            raise httpx.ConnectError("dropped", request=request)
        if len(seen) == 2:
            return httpx.Response(503)
        return httpx.Response(200, text="page")

    assert _fetch(handler) == "page"
    assert seen[:2] == ["93.184.216.34", "93.184.216.35"] and len(seen) == 3


def test_giving_up_says_why(monkeypatch: pytest.MonkeyPatch) -> None:
    _public_dns(monkeypatch, "93.184.216.34")

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(PriceError) as e:
        _fetch(down)
    assert e.value.code == "price.unreachable"

    async def hangs(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200)

    with pytest.raises(PriceError) as e:
        _fetch(hangs, budget=0.05)
    assert e.value.code == "price.timeout"


def test_a_redirect_into_the_servers_network_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _public_dns(monkeypatch, "93.184.216.34")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://127.0.0.1/secret"})

    with pytest.raises(PriceError) as e:
        _fetch(handler)
    assert e.value.code == "price.blocked_host"
