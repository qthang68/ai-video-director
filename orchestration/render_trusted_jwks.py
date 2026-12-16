"""Pinned HTTPS JWKS fetch with bounded cache and fail-closed key rotation."""

import json
import time
from urllib.parse import urlparse
from urllib.request import Request, urlopen


class JWKSError(ValueError):
    pass


class TrustedJWKS:
    def __init__(self, issuer, jwks_url, *, ttl=300, transport=None):
        parsed = urlparse(jwks_url)
        if (
            not issuer.startswith("https://")
            or parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.fragment
            or not 1 <= ttl <= 3600
        ):
            raise JWKSError("Invalid pinned HTTPS configuration")
        self.issuer = issuer
        self.url = jwks_url
        self.ttl = ttl
        self.transport = transport or self._fetch
        self._cache = None
        self._until = 0

    @staticmethod
    def _fetch(url):
        with urlopen(
            Request(url, headers={"Accept": "application/json"}), timeout=5
        ) as response:
            if response.geturl() != url:
                raise JWKSError("Redirect forbidden")
            data = response.read(65537)
            if len(data) > 65536:
                raise JWKSError("JWKS too large")
            return json.loads(data)

    def keys(self, *, refresh=False):
        now = time.monotonic()
        if not refresh and self._cache is not None and now < self._until:
            return self._cache
        try:
            data = self.transport(self.url)
            keys = data["keys"]
            if not isinstance(keys, list) or not 1 <= len(keys) <= 32:
                raise ValueError()
            kids = set()
            for k in keys:
                if (
                    not isinstance(k, dict)
                    or k.get("kty") != "RSA"
                    or k.get("alg", "RS256") != "RS256"
                    or not isinstance(k.get("kid"), str)
                    or not k["kid"]
                    or k["kid"] in kids
                    or not isinstance(k.get("n"), str)
                    or not isinstance(k.get("e"), str)
                ):
                    raise ValueError()
                kids.add(k["kid"])
        except (ValueError, TypeError, KeyError, TimeoutError, OSError) as exc:
            self._cache = None
            self._until = 0
            raise JWKSError("Trusted JWKS retrieval failed") from exc
        self._cache = {"keys": keys}
        self._until = now + self.ttl
        return self._cache

    def for_kid(self, kid):
        if not isinstance(kid, str) or not kid:
            raise JWKSError("Unknown kid")
        keys = self.keys()
        if any(k["kid"] == kid for k in keys["keys"]):
            return keys
        keys = self.keys(refresh=True)
        if not any(k["kid"] == kid for k in keys["keys"]):
            raise JWKSError("Unknown kid")
        return keys
