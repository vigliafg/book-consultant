from __future__ import annotations

import pytest

from book_consultant.research.safety import (
    UnsafeURLError,
    is_public_address,
    normalize_url,
    validate_url,
)


def _resolver(*addresses: str):
    def resolve(host: str, port: int):
        return addresses

    return resolve


def test_public_url_is_accepted_and_normalized():
    validated = validate_url(
        "HTTPS://Example.COM:443/path?q=1#frammento",
        resolver=_resolver("93.184.216.34"),
    )

    assert validated.url == "https://example.com/path?q=1"
    assert validated.host == "example.com"
    assert validated.port == 443
    assert validated.addresses == ("93.184.216.34",)


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/file",
        "javascript:alert(1)",
        "gopher://example.com/",
    ],
)
def test_non_http_schemes_are_rejected(url):
    with pytest.raises(UnsafeURLError):
        validate_url(url, resolver=_resolver("93.184.216.34"))


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/",
        "http://LOCALHOST./admin",
        "http://app.localhost/",
        "http://printer.local/",
        "http://metadata.google.internal/",
        "http://user:pass@example.com/",
        "http://example.com:8080/",
        "http://example.com:22/",
    ],
)
def test_blocked_hosts_credentials_and_ports(url):
    with pytest.raises(UnsafeURLError):
        validate_url(url, resolver=_resolver("93.184.216.34"))


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://127.1.2.3/",
        "http://0.0.0.0/",
        "http://10.0.0.1/",
        "http://172.16.4.1/",
        "http://192.168.1.10/",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.64.0.1/",
        "http://198.18.0.1/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[fe80::1]/",
    ],
)
def test_private_loopback_and_metadata_addresses_are_rejected(url):
    with pytest.raises(UnsafeURLError):
        validate_url(url)


def test_dns_answers_must_all_be_public():
    with pytest.raises(UnsafeURLError):
        validate_url(
            "https://example.com/",
            resolver=_resolver("93.184.216.34", "10.0.0.7"),
        )
    with pytest.raises(UnsafeURLError):
        validate_url("https://example.com/", resolver=_resolver("127.0.0.1"))


def test_resolution_failure_is_rejected():
    def failing(host: str, port: int):
        raise OSError("nope")

    with pytest.raises(UnsafeURLError):
        validate_url("https://example.com/", resolver=failing)

    with pytest.raises(UnsafeURLError):
        validate_url("https://example.com/", resolver=_resolver())


def test_public_address_helper():
    assert is_public_address("8.8.8.8")
    assert is_public_address("2606:4700:4700::1111")
    assert not is_public_address("127.0.0.1")
    assert not is_public_address("10.1.2.3")
    assert not is_public_address("169.254.169.254")
    assert not is_public_address("non-un-indirizzo")


def test_public_ipv6_url_keeps_brackets():
    validated = validate_url("https://[2606:4700:4700::1111]/x")
    assert validated.url == "https://[2606:4700:4700::1111]/x"
    assert (
        normalize_url("https://[2606:4700:4700::1111]:443/x#y")
        == "https://[2606:4700:4700::1111]/x"
    )


def test_normalize_url_removes_default_port_and_fragment():
    assert normalize_url("HTTPS://Example.com:443/a#b") == "https://example.com/a"
    assert normalize_url("http://example.com:80") == "http://example.com/"
    assert normalize_url("http://example.com:8081/a") == "http://example.com:8081/a"
