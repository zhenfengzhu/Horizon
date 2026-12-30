"""Fetch an HTTPS article from a configured feed behind fake-IP DNS."""

import ipaddress
import httpx
from ..common.url_security import (
    UnsafeURLError,
    _resolve_hostname,
    _read_bounded_body,
    validate_http_url,
    validate_public_http_url,
)

_FAKE_DNS = ipaddress.ip_network("198.18.0.0/15")


async def fetch_pinned(
    url: str, direct: httpx.AsyncClient, headers: dict, limit: int
) -> httpx.Response:
    """Resolve only the publisher host via HTTPS. Never connect to a synthetic IP.

    The caller supplies a fresh direct client per article. Pin both the validated
    IP and the TLS name. Never inherit cookies, auth, or follow redirects here.
    """
    target = httpx.URL(validate_http_url(url))
    name = target.raw_host.decode("ascii")
    if target.scheme != "https" or target.port not in (None, 443) or "." not in name:
        raise UnsafeURLError("Public RSS fallback requires a publisher HTTPS origin")
    try:
        ipaddress.ip_address(name)
    except ValueError:
        pass
    else:
        raise UnsafeURLError("RSS fallback requires a host name")
    local = await _resolve_hostname(name, 443)
    if not local or any(ipaddress.ip_address(a) not in _FAKE_DNS for a in local):
        raise UnsafeURLError("RSS fallback requires synthetic DNS answers only")
    for attempt in range(2):
        try:
            async with direct.stream(
                "GET",
                "https://dns.google/resolve",
                params={"name": name, "type": "A"},
                headers={"Accept": "application/dns-json"},
                follow_redirects=False,
            ) as answer:
                answer.raise_for_status()
                payload = (await _read_bounded_body(answer, 65536)).json()
            break
        except httpx.TransportError:
            if attempt:
                raise
    if (
        not isinstance(payload, dict)
        or payload.get("Status") != 0
        or not isinstance(payload.get("Answer"), list)
    ):
        raise UnsafeURLError("No public DNS answer for publisher")
    addresses = []
    for record in payload["Answer"]:
        if not isinstance(record, dict) or record.get("type") not in (1, 28):
            continue
        try:
            address = ipaddress.ip_address(str(record.get("data", "")))
        except ValueError as exc:
            raise UnsafeURLError("Invalid DNS address") from exc
        pinned = target.copy_with(host=str(address))
        await validate_public_http_url(str(pinned))
        if address.version == 4:
            addresses.append(pinned)
    if not addresses:
        raise UnsafeURLError("No verified IPv4 address for publisher")
    for attempt, pinned in enumerate(addresses[:2]):
        try:
            async with direct.stream(
                "GET",
                pinned,
                headers={**headers, "Host": name},
                extensions={"sni_hostname": name},
                follow_redirects=False,
            ) as response:
                response.raise_for_status()
                return await _read_bounded_body(response, limit)
        except httpx.TransportError:
            if attempt or len(addresses) < 2:
                raise
