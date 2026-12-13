"""Read a product's price from a web page (JSON-LD, meta tags, microdata, then price elements).

Everything the app stores is in rial; pages that show toman are converted (x10)."""

from __future__ import annotations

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

MAX_BYTES = 2_000_000
MAX_REDIRECTS = 3
TIMEOUT_S = 10.0

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_TOMAN = re.compile(r"تومان|تومن|toman|\bIRT\b|ﺗﻮﻣﺎﻥ", re.I)
_RIAL = re.compile(r"ریال|ريال|rial|\bIRR\b", re.I)
_NUMBER = re.compile(r"\d[\d,٬،.\s]*\d|\d")
_OLD = re.compile(
    r"old|del|strike|before|was|regular-price|compare|original|discount-price-old", re.I
)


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


def parse_amount(text: str) -> Decimal | None:
    """The first number in '۱٬۲۵۰٬۰۰۰ تومان' or '1,250,000' (separators dropped)."""
    t = text.translate(_DIGITS)
    m = _NUMBER.search(t)
    if not m:
        return None
    raw = re.sub(r"[\s,٬،]", "", m.group(0))
    if raw.count(".") > 1:  # 1.250.000: dots as thousands separators
        raw = raw.replace(".", "")
    elif (
        "." in raw
        and len(raw.split(".")[1]) == 3
        and len(raw.split(".")[0]) <= 3
        and "," in m.group(0)
    ):
        raw = raw.replace(".", "")
    try:
        v = Decimal(raw)
    except InvalidOperation:
        return None
    return v if v > 0 else None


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
            or _OLD.search(classes)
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


def _public(host: str) -> bool:
    """True when every resolved address is public; no DNS answer raises `price.dns_failed`."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError as e:
        raise PriceError("price.dns_failed") from e
    return bool(infos) and all(_ok_ip(ipaddress.ip_address(i[4][0])) for i in infos)


def check_url(url: str, *, resolve: bool = True) -> str:
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise PriceError("price.bad_url")
    if parts.port not in (None, 80, 443):
        raise PriceError("price.bad_url")
    try:
        literal = ipaddress.ip_address(parts.hostname)
    except ValueError:
        literal = None
    if literal is not None and not _ok_ip(literal):
        raise PriceError("price.blocked_host")
    if literal is None and (
        parts.hostname == "localhost" or (resolve and not _public(parts.hostname))
    ):
        raise PriceError("price.blocked_host")
    return parts.geturl()


async def fetch_html(url: str, client: httpx.AsyncClient, *, resolve: bool = True) -> str:
    """GET the page, following a few redirects (each one checked), reading at most MAX_BYTES."""
    current = check_url(url, resolve=resolve)
    for _ in range(MAX_REDIRECTS + 1):
        try:
            async with client.stream(
                "GET",
                current,
                follow_redirects=False,
                timeout=TIMEOUT_S,
                headers={
                    "User-Agent": "Mozilla/5.0 (compatible; Gridora price check)",
                    "Accept-Language": "fa,en;q=0.8",
                },
            ) as r:
                if r.is_redirect and r.headers.get("location"):
                    current = check_url(urljoin(current, r.headers["location"]), resolve=resolve)
                    continue
                if r.status_code >= 400:
                    raise PriceError("price.page_error", status=r.status_code)
                body = bytearray()
                async for chunk in r.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        break
                return bytes(body[:MAX_BYTES]).decode(r.encoding or "utf-8", errors="replace")
        except httpx.HTTPError as e:
            raise PriceError("price.unreachable") from e
    raise PriceError("price.too_many_redirects")
