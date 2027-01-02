"""Read a product's price from a web page (JSON-LD, meta tags, microdata, then price elements).

Everything the app stores is in rial; pages that show toman are converted (x10)."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import re
import socket
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup, Tag

Unit = Literal["rial", "toman"]

MAX_BYTES = 3_000_000
MAX_REDIRECTS = 5
# Generous on purpose: the server may sit on a slow or unreliable line.
TIMEOUT = httpx.Timeout(30.0, connect=15.0)
ATTEMPTS = 3
BACKOFF_S = (1.0, 3.0, 5.0)
BUDGET_S = 60.0  # one link, all attempts and redirects together
_RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_TOMAN = re.compile(r"تومان|تومن|toman|\bIRT\b|ﺗﻮﻣﺎﻥ", re.I)
_RIAL = re.compile(r"ریال|ريال|rial|\bIRR\b", re.I)
# digits grouped by spaces ("1 250 000") or by , ٬ ، . ; two numbers side by side stay two
_NUMBER = re.compile(
    r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?![\d,٬،.])|\d+(?:[,٬،.]\d+)*(?![\d])"
)
_THOUSANDS = re.compile(r"[1-9]\d{0,2}\.\d{3}")  # rial and toman have no third decimal
_PERCENT = re.compile(r"\s*[%٪]")
# whole words of a class name that mean "the price before the discount"
_OLD = frozenset(
    "old del deleted strike strikethrough linethrough before was compare original previous prev"
    .split()
)
_REGULAR = re.compile(r"regular[-_]?price", re.I)


class PriceError(Exception):
    """A readable reason (`code` is mapped to a message by the screen)."""

    def __init__(self, code: str, **info: Any) -> None:
        super().__init__(code)
        self.code = code
        self.info = info


@dataclass(frozen=True)
class Found:
    amount: Decimal  # as the page shows it
    unit: Unit | None  # None: the page does not say
    source: str  # which rule found it


def _old_price(classes: str) -> bool:
    """ "price-old", "oldPrice", "was_price"; not "model-price", "golden" or "bold"."""
    words = re.split(r"[^A-Za-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", classes))
    return bool(_OLD.intersection(w.lower() for w in words)) or bool(_REGULAR.search(classes))


def _amount(raw: str) -> Decimal | None:
    t = re.sub(r"[\s,٬،]", "", raw)
    if t.count(".") > 1 or _THOUSANDS.fullmatch(t):  # 1.250.000 and 12.500: thousands
        t = t.replace(".", "")
    try:
        v = Decimal(t)
    except InvalidOperation:
        return None
    return v if v > 0 else None


def parse_amount(text: str) -> Decimal | None:
    """The price in a text such as "پک ۲ عددی ۱۲۰٬۰۰۰ تومان": the number next to the currency
    word; without one, the first number of four digits or more; else the first number."""
    t = text.translate(_DIGITS)
    found = [
        (m, v)
        for m in _NUMBER.finditer(t)
        if not _PERCENT.match(t, m.end()) and (v := _amount(m.group(0))) is not None
    ]
    if not found:
        return None
    money = [*_TOMAN.finditer(t), *_RIAL.finditer(t)]
    for m, v in found:  # "120,000 تومان" first, then "تومان: 120,000"
        if any(0 <= u.start() - m.end() <= 3 for u in money):
            return v
    for m, v in found:
        if any(0 <= m.start() - u.end() <= 3 for u in money):
            return v
    return next((v for _m, v in found if v >= 1000), found[0][1])


def unit_of(text: str) -> Unit | None:
    if _TOMAN.search(text):
        return "toman"
    if _RIAL.search(text):
        return "rial"
    return None


def _unit_from_code(code: str | None) -> Unit | None:
    c = (code or "").strip().upper()
    if c in ("IRT", "TOMAN"):
        return "toman"
    if c in ("IRR", "RIAL"):
        return "rial"
    return None


def _ld_offers(node: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if isinstance(node, list):
        for x in node:
            out += _ld_offers(x)
    elif isinstance(node, dict):
        if "price" in node or "lowPrice" in node:
            out.append(node)
        for k in ("offers", "@graph", "mainEntity", "itemListElement"):
            if k in node:
                out += _ld_offers(node[k])
    return out


def find_price(html: str) -> Found:
    soup = BeautifulSoup(html, "html.parser")
    # 1. structured data
    for s in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        try:
            data = json.loads(s.string or s.get_text() or "")
        except ValueError:
            continue
        for offer in _ld_offers(data):
            amount = parse_amount(str(offer.get("price", offer.get("lowPrice", ""))))
            if amount:
                return Found(
                    amount, _unit_from_code(str(offer.get("priceCurrency", ""))), "json-ld"
                )
    # 2. meta tags
    for key in ("product:price:amount", "og:price:amount", "twitter:data1"):
        tag = soup.find("meta", property=key) or soup.find("meta", attrs={"name": key})
        if isinstance(tag, Tag) and tag.get("content"):
            amount = parse_amount(str(tag["content"]))
            if amount:
                cur = soup.find("meta", attrs={"property": key.replace("amount", "currency")})
                code = str(cur.get("content")) if isinstance(cur, Tag) else None
                return Found(amount, _unit_from_code(code) or unit_of(str(tag["content"])), "meta")
    # 3. microdata
    for tag in soup.find_all(itemprop="price"):
        text = str(tag.get("content") or tag.get_text(" ", strip=True))
        amount = parse_amount(text)
        if amount:
            cur = tag.find_parent(attrs={"itemscope": True})
            code = None
            if isinstance(cur, Tag):
                c = cur.find(itemprop="priceCurrency")
                code = str(c.get("content") or c.get_text()) if isinstance(c, Tag) else None
            return Found(amount, _unit_from_code(code) or unit_of(text), "microdata")
    # 4. elements that look like a price, skipping crossed-out old prices
    for tag in soup.find_all(True, class_=re.compile("price|قیمت", re.I)):
        if not isinstance(tag, Tag) or tag.name in ("script", "style"):
            continue
        classes = " ".join(tag.get("class") or [])
        if (
            tag.name in ("del", "s", "strike")
            or _old_price(classes)
            or tag.find_parent(["del", "s", "strike"])
        ):
            continue
        text = tag.get_text(" ", strip=True)
        if len(text) > 80:
            continue
        amount = parse_amount(text)
        if amount:
            return Found(
                amount,
                unit_of(text)
                or unit_of(tag.parent.get_text(" ", strip=True)[:120] if tag.parent else ""),
                "element",
            )
    raise PriceError("price.not_found")


def to_rial(found: Found, unit: Unit | None) -> Decimal:
    """Rial from the person's answer, else what the page says; unknown is an error."""
    u = unit or found.unit
    if u is None:
        raise PriceError("price.unit_unknown", amount=str(found.amount))
    return found.amount * 10 if u == "toman" else found.amount


# --- fetching, without letting a link reach the server's own network ---


def _allowed_nets() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """Networks price links may reach: GRIDORA_PRICE_ALLOW_NETS (CIDRs, comma-separated).

    For hosts whose DNS or VPN answers real sites with fake addresses (198.18.0.0/15, say).
    """
    nets: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for part in os.environ.get("GRIDORA_PRICE_ALLOW_NETS", "").split(","):
        if part.strip():
            try:
                nets.append(ipaddress.ip_network(part.strip(), strict=False))
            except ValueError:
                continue
    return nets


def _ok_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return ip.is_global or any(ip in n for n in _allowed_nets())


def resolve_public(host: str) -> list[str]:
    """The addresses of `host`, IPv4 first (containers often have no IPv6 route). Every one of them
    must be allowed; no DNS answer raises `price.dns_failed`."""
    error: OSError | None = None
    for _ in range(ATTEMPTS):
        try:
            infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
            break
        except OSError as e:
            error = e
    else:
        raise PriceError("price.dns_failed") from error
    ips = sorted({str(i[4][0]) for i in infos}, key=lambda a: (":" in a, a))
    if not ips or not all(_ok_ip(ipaddress.ip_address(a)) for a in ips):
        raise PriceError("price.blocked_host")
    return ips


def _literal(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def check_url(url: str, *, resolve: bool = True) -> str:
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise PriceError("price.bad_url")
    if parts.port not in (None, 80, 443):
        raise PriceError("price.bad_url")
    literal = _literal(parts.hostname)
    if literal is not None:
        if not _ok_ip(literal):
            raise PriceError("price.blocked_host")
    elif parts.hostname == "localhost":
        raise PriceError("price.blocked_host")
    elif resolve:
        resolve_public(parts.hostname)
    return parts.geturl()


def proxy_url() -> str | None:
    """GRIDORA_PRICE_PROXY: an HTTP(S) proxy for price pages (for networks that need one)."""
    return os.environ.get("GRIDORA_PRICE_PROXY", "").strip() or None


def make_client() -> httpx.AsyncClient:
    # No keep-alive: connections are made to checked IP addresses, and two sites can share one.
    return httpx.AsyncClient(
        proxy=proxy_url(), trust_env=False, limits=httpx.Limits(max_keepalive_connections=0)
    )


async def _targets(url: str, resolve: bool) -> list[str | None]:
    """The addresses to connect to. The name is resolved ONCE, checked, and that very address is
    used, so a DNS server cannot answer "public" to the check and "internal" to the connection.
    With a proxy the proxy resolves names (None: request the URL as written)."""
    host = urlsplit(url).hostname or ""
    if not resolve or _literal(host) is not None:
        return [None]
    if proxy_url():
        try:
            await asyncio.to_thread(resolve_public, host)
        except PriceError as e:
            if e.code != "price.dns_failed":
                raise
        return [None]
    return list(await asyncio.to_thread(resolve_public, host))


async def _get_once(
    client: httpx.AsyncClient, url: str, ip: str | None, cookies: dict[str, str]
) -> tuple[int, str | None, str]:
    """(status, redirect target, body) of one GET."""
    original = httpx.URL(url)
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; Gridora price check)",
        "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
        "Accept-Language": "fa,en;q=0.8",
    }
    if cookies:
        headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    extensions: dict[str, Any] = {}
    target = original
    if ip is not None:
        headers["Host"] = original.netloc.decode("ascii")
        extensions["sni_hostname"] = original.raw_host.decode("ascii")
        target = original.copy_with(host=ip)
    async with client.stream(
        "GET",
        target,
        follow_redirects=False,
        timeout=TIMEOUT,
        headers=headers,
        extensions=extensions,
    ) as r:
        cookies.update(dict(r.cookies.items()))
        client.cookies.clear()  # the client's jar is keyed by IP: never share it between sites
        if r.is_redirect and r.headers.get("location"):
            return r.status_code, urljoin(url, r.headers["location"]), ""
        if r.status_code >= 400:
            return r.status_code, None, ""
        body = bytearray()
        async for chunk in r.aiter_bytes():
            body += chunk
            if len(body) > MAX_BYTES:
                break
        text = bytes(body[:MAX_BYTES]).decode(r.encoding or "utf-8", errors="replace")
        return r.status_code, None, text


async def _get(
    client: httpx.AsyncClient, url: str, cookies: dict[str, str], resolve: bool
) -> tuple[int, str | None, str]:
    """One page, retried on a dropped connection, a timeout or a "try later" status."""
    ips = await _targets(url, resolve)
    tries = max(ATTEMPTS, min(len(ips), 4))  # give every address a chance
    for n in range(tries):
        last = n == tries - 1
        try:
            got = await _get_once(client, url, ips[n % len(ips)], cookies)
        except httpx.HTTPError as e:
            if last:
                raise PriceError("price.unreachable") from e
        else:
            if got[0] not in _RETRY_STATUS or last:
                return got
        await asyncio.sleep(BACKOFF_S[min(n, len(BACKOFF_S) - 1)])
    raise PriceError("price.unreachable")  # not reachable: the loop returns or raises


async def fetch_html(
    url: str, client: httpx.AsyncClient, *, resolve: bool = True, budget: float = BUDGET_S
) -> str:
    """GET the page, following a few redirects (each one checked), reading at most MAX_BYTES."""
    current = check_url(url, resolve=False)
    cookies: dict[str, dict[str, str]] = {}
    try:
        async with asyncio.timeout(budget):
            for _ in range(MAX_REDIRECTS + 1):
                jar = cookies.setdefault(urlsplit(current).hostname or "", {})
                status, location, body = await _get(client, current, jar, resolve)
                if location:
                    current = check_url(location, resolve=False)
                    continue
                if status >= 400:
                    raise PriceError("price.page_error", status=status)
                return body
    except TimeoutError as e:
        raise PriceError("price.timeout") from e
    raise PriceError("price.too_many_redirects")
