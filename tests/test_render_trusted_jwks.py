import pytest

from orchestration.render_trusted_jwks import JWKSError, TrustedJWKS

K = lambda kid: {"kid": kid, "kty": "RSA", "alg": "RS256", "n": "abc", "e": "AQAB"}


def test_https_required():
    with pytest.raises(JWKSError):
        TrustedJWKS("https://issuer", "http://issuer/keys")


def test_cached():
    calls = []

    def get(url):
        calls.append(url)
        return {"keys": [K("a")]}

    c = TrustedJWKS("https://issuer", "https://issuer/keys", transport=get)
    c.keys()
    c.keys()
    assert len(calls) == 1


def test_rotation():
    calls = []

    def get(url):
        calls.append(1)
        return {"keys": [K("a" if len(calls) == 1 else "b")]}

    c = TrustedJWKS("https://issuer", "https://issuer/keys", transport=get)
    c.keys()
    assert c.for_kid("b")["keys"][0]["kid"] == "b"


def test_unknown_kid():
    c = TrustedJWKS(
        "https://issuer", "https://issuer/keys", transport=lambda _: {"keys": [K("a")]}
    )
    with pytest.raises(JWKSError):
        c.for_kid("missing")


def test_duplicate_kid():
    c = TrustedJWKS(
        "https://issuer",
        "https://issuer/keys",
        transport=lambda _: {"keys": [K("a"), K("a")]},
    )
    with pytest.raises(JWKSError):
        c.keys()


def test_empty_keys():
    c = TrustedJWKS(
        "https://issuer", "https://issuer/keys", transport=lambda _: {"keys": []}
    )
    with pytest.raises(JWKSError):
        c.keys()


def test_failed_refresh_clears_cache():
    calls = []

    def get(_):
        calls.append(1)
        return {"keys": [K("a")]} if len(calls) == 1 else {}

    c = TrustedJWKS("https://issuer", "https://issuer/keys", transport=get)
    c.keys()
    with pytest.raises(JWKSError):
        c.keys(refresh=True)
    assert c._cache is None


def test_invalid_ttl():
    with pytest.raises(JWKSError):
        TrustedJWKS("https://issuer", "https://issuer/keys", ttl=0)
