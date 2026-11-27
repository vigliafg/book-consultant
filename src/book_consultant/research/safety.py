"""Guardie SSRF: URL ammessi e indirizzi che non si possono raggiungere.

La regola è semplice: solo ``http``/``https``, solo porte 80/443, niente
credenziali nell'URL, e il nome deve risolvere esclusivamente su indirizzi
pubblici. Ogni redirect viene rivalidato, quindi una pagina pubblica non può
portare il fetcher su loopback, rete privata o endpoint di metadati.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

ALLOWED_SCHEMES = frozenset({"http", "https"})
ALLOWED_PORTS = frozenset({80, 443})
DEFAULT_PORTS = {"http": 80, "https": 443}
BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "metadata",
        "metadata.google.internal",
        "metadata.google",
        "instance-data",
        "kubernetes.default",
        "kubernetes.default.svc",
    }
)
BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")

Resolver = Callable[[str, int], Iterable[str]]


class UnsafeURLError(ValueError):
    """URL non ammesso: schema, host, porta o indirizzo non pubblico."""


@dataclass(frozen=True)
class ValidatedURL:
    """URL normalizzato con gli indirizzi su cui risolve."""

    url: str
    scheme: str
    host: str
    port: int
    addresses: tuple[str, ...]


def normalize_url(url: str) -> str:
    """Forma canonica per deduplica e cache: niente frammento, host minuscolo."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if ":" in host:
        host = f"[{host}]"
    port = parts.port
    netloc = host
    if port is not None and port != DEFAULT_PORTS.get(scheme):
        netloc = f"{host}:{port}"
    path = parts.path or "/"
    return urlunsplit((scheme, netloc, path, parts.query, ""))


def is_public_address(address: str) -> bool:
    """True solo per indirizzi pubblici instradabili."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    if ip.version == 6 and ip.scope_id:
        return False
    return ip.is_global and not ip.is_multicast


def _default_resolver(host: str, port: int) -> tuple[str, ...]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses: list[str] = []
    for info in infos:
        address = info[4][0]
        if address not in addresses:
            addresses.append(address)
    return tuple(addresses)


def validate_url(
    raw: str,
    *,
    resolver: Resolver | None = None,
) -> ValidatedURL:
    """Valida schema, host, porta e indirizzi; solleva ``UnsafeURLError``."""
    text = (raw or "").strip()
    if not text:
        raise UnsafeURLError("URL vuoto")
    if any(char in text for char in "\r\n\t "):
        raise UnsafeURLError("L'URL contiene spazi o caratteri di controllo")
    try:
        parts = urlsplit(text)
    except ValueError as exc:
        raise UnsafeURLError("URL non valido") from exc
    scheme = parts.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise UnsafeURLError("Solo URL http e https sono ammessi")
    if parts.username or parts.password:
        raise UnsafeURLError("L'URL non può contenere credenziali")
    host = (parts.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise UnsafeURLError("L'URL non ha un host")
    if host in BLOCKED_HOSTNAMES or host.endswith(BLOCKED_SUFFIXES):
        raise UnsafeURLError(f"Host non ammesso: {host}")
    try:
        port = parts.port or DEFAULT_PORTS[scheme]
    except ValueError as exc:
        raise UnsafeURLError("Porta non valida") from exc
    if port not in ALLOWED_PORTS:
        raise UnsafeURLError("Solo le porte 80 e 443 sono ammesse")
    try:
        ascii_host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise UnsafeURLError("Nome host non valido") from exc
    literal = _ip_literal(ascii_host)
    if literal is not None:
        if not is_public_address(literal):
            raise UnsafeURLError(f"Indirizzo non pubblico: {literal}")
        addresses = (literal,)
    else:
        resolve = resolver or _default_resolver
        try:
            resolved = tuple(resolve(ascii_host, port))
        except OSError as exc:
            raise UnsafeURLError(
                f"Impossibile risolvere l'host {ascii_host}"
            ) from exc
        if not resolved:
            raise UnsafeURLError(f"Impossibile risolvere l'host {ascii_host}")
        for address in resolved:
            if not is_public_address(address):
                raise UnsafeURLError(
                    f"L'host {ascii_host} risolve su un indirizzo non pubblico"
                )
        addresses = resolved
    netloc = ascii_host
    if ":" in ascii_host:
        netloc = f"[{ascii_host}]"
    if port != DEFAULT_PORTS[scheme]:
        netloc = f"{netloc}:{port}"
    path = parts.path or "/"
    safe = urlunsplit((scheme, netloc, path, parts.query, ""))
    return ValidatedURL(
        url=safe,
        scheme=scheme,
        host=ascii_host,
        port=port,
        addresses=addresses,
    )


def _ip_literal(host: str) -> str | None:
    candidate = host
    if candidate.startswith("[") and candidate.endswith("]"):
        candidate = candidate[1:-1]
    try:
        ipaddress.ip_address(candidate)
    except ValueError:
        return None
    return candidate


__all__ = [
    "ALLOWED_PORTS",
    "ALLOWED_SCHEMES",
    "UnsafeURLError",
    "ValidatedURL",
    "is_public_address",
    "normalize_url",
    "validate_url",
]
