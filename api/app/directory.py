"""Supplier contacts are independent of orders, call destinations and quoted prices."""
import asyncio
import hashlib
import ipaddress
import json
import re
import socket
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx

from .config import settings
from .store import directory, now_iso


def key(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def host(url):
    try:
        u = urlsplit(url)
        if (u.scheme == "https" and u.hostname and "." in u.hostname and not u.username
                and not u.password and u.port in (None, 443) and u.netloc.lower() in
                (u.hostname, u.hostname + ":443") and re.fullmatch(r"[a-z0-9.-]+", u.hostname)):
            return u.hostname
    except (ValueError, TypeError, UnicodeError):
        pass
    return None


class Contacts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden = True
        href = dict(attrs).get("href") or ""
        if tag == "a" and href.lower().startswith("tel:"):
            self.values.append(href[4:])

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.values.append(data)


async def fetch_page(url):
    """Pin the connection to a public IPv4 address. Keep TLS hostname verification."""
    domain = host(url)
    if not domain:
        return ""
    addresses = await asyncio.get_running_loop().getaddrinfo(
        domain, 443, family=socket.AF_INET, type=socket.SOCK_STREAM)
    ip = ipaddress.ip_address(addresses[0][4][0])
    if not ip.is_global or ip.is_multicast:
        return ""
    target = httpx.URL(url).copy_with(host=str(ip))
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
        async with client.stream("GET", target, headers={"Host": domain, "Accept-Encoding": "identity"},
                                 extensions={"sni_hostname": domain}) as response:
            if (response.status_code != 200 or "text/html" not in response.headers.get("content-type", "")
                    or response.headers.get("content-encoding", "identity") != "identity"):
                return ""
            buf = bytearray()
            async for chunk in response.aiter_raw():
                buf.extend(chunk)
                if len(buf) > 750000:
                    return ""
            return buf.decode("utf-8", "replace")


def digits(value):
    return re.sub(r"[^0-9]", "", value.replace("(0)", "")).removeprefix("00")


async def verify(url, phone):
    if not host(url) or not re.fullmatch(r"(?:[+]|00)[0-9 ()/.-]+", phone) or not 8 <= len(digits(phone)) <= 15:
        return "unconfirmed"
    try:
        page = Contacts()
        page.feed(await asyncio.wait_for(fetch_page(url), timeout=6))
        for value in page.values:
            for number in re.findall(r"(?:[+]|00)[0-9 ()/.-]{8,40}", value):
                if digits(phone) == digits(number):
                    return "phone_matched"
    except (httpx.HTTPError, OSError, ValueError, UnicodeError, IndexError, AssertionError):
        pass
    return "unconfirmed"


def origin():
    return "mock" if settings.mock_grok else "grok"


def normalize(value):
    return " ".join(value.casefold().split())


async def discover(raw, material, destination):
    """Validate leads before saving, ignoring model-provided IDs and verification claims."""
    seen = set()
    rows, links = [], []
    for item in raw:
        if not isinstance(item, dict):
            continue
        def field(name):
            value = item.get(name)
            return value.strip() if isinstance(value, str) and len(value) <= 1500 else ""
        name, phone, source = field("name"), field("phone"), field("source_url")
        domain = host(source)
        if not name or not phone or not domain:
            continue
        sid = key(origin(), normalize(name), domain.removeprefix("www."))
        if sid in seen:
            continue
        seen.add(sid)
        rows.append(dict(id=sid, origin=origin(), name=name, phone=phone, location=field("location"),
                         source_url=source, checked_at=now_iso()))
        canonical = normalize(material["canonical_name"])
        spec, dest = normalize(material.get("spec") or ""), normalize(destination)
        product = field("product_url")
        links.append(dict(id=key(sid, canonical, dest, spec), supplier_id=sid, material=canonical,
                          destination=dest, spec=spec, product_url=product if host(product) else None,
                          evidence=field("evidence"), seen_at=now_iso()))
    slots = asyncio.Semaphore(4)

    async def check(row):
        async with slots:
            row["verification_status"] = ("mock" if settings.mock_grok else
                                          await verify(row["source_url"], row["phone"]))
    await asyncio.gather(*(check(row) for row in rows))
    return rows, links


def candidate(row, link):
    return {**{k: row[k] for k in ("name", "phone", "location", "source_url", "verification_status")},
            "supplier_id": row["id"], "product_url": link["product_url"], "evidence": link["evidence"],
            "previous_orders": 0}


async def save(raw, material, destination):
    rows, links = await discover(raw, material, destination)
    await directory.upsert_many("suppliers", rows)
    await directory.upsert_many("supplier_materials", links)
    return [candidate(r, link) for r, link in zip(rows, links)]


async def cached(material, destination):
    links = await directory.list("supplier_materials", material=normalize(material["canonical_name"]),
                                 destination=normalize(destination))
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    matches = [link for link in links if link["spec"] == normalize(material.get("spec") or "")
               and datetime.fromisoformat(link["seen_at"]) >= cutoff]
    if not matches:
        return []
    contacts = {row["id"]: row for row in await directory.list("suppliers", origin=origin())
                if row["verification_status"] in ("mock", "phone_matched")
                and datetime.fromisoformat(row["checked_at"]) >= cutoff}
    return [candidate(contacts[m["supplier_id"]], m) for m in matches if m["supplier_id"] in contacts]
