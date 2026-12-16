"""
V3 OIDC Discovery & Issuer Pinning.

Offline-testable discovery verification.
No production authorization.
"""

from __future__ import annotations

import json
import time
from urllib.parse import urlparse
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
)


class DiscoveryError(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise DiscoveryError("Redirect forbidden")


class OIDCDiscovery:
    def __init__(
        self,
        issuer,
        *,
        ttl=300,
        transport=None,
    ):

        parsed = urlparse(issuer)

        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or not isinstance(ttl, int)
            or isinstance(ttl, bool)
            or not 1 <= ttl <= 3600
        ):
            raise DiscoveryError("Invalid trusted issuer configuration")

        self.issuer = issuer.rstrip("/")

        self.discovery_url = self.issuer + "/.well-known/openid-configuration"

        self.ttl = ttl
        self.transport = transport or self._fetch

        self._cache = None
        self._expires = 0

    @staticmethod
    def _fetch(url):

        opener = build_opener(NoRedirect())

        request = Request(
            url,
            headers={"Accept": "application/json"},
        )

        with opener.open(
            request,
            timeout=5,
        ) as response:
            data = response.read(65537)

            if len(data) > 65536:
                raise DiscoveryError("Discovery metadata too large")

            return json.loads(data)

    def discover(self, *, refresh=False):

        now = time.monotonic()

        if not refresh and self._cache is not None and now < self._expires:
            return self._cache

        try:
            metadata = self.transport(self.discovery_url)

            if not isinstance(metadata, dict):
                raise DiscoveryError("Invalid discovery metadata")

            if metadata.get("issuer") != self.issuer:
                raise DiscoveryError("Issuer mismatch")

            jwks_uri = metadata.get("jwks_uri")

            if not isinstance(jwks_uri, str):
                raise DiscoveryError("Missing JWKS URI")

            parsed = urlparse(jwks_uri)

            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.fragment
            ):
                raise DiscoveryError("Invalid JWKS URI")

            # Conservative same-origin policy.
            issuer_url = urlparse(self.issuer)

            if parsed.hostname != issuer_url.hostname or parsed.port != issuer_url.port:
                raise DiscoveryError("JWKS origin mismatch")

            result = {
                "issuer": self.issuer,
                "jwks_uri": jwks_uri,
                "verified": True,
                "production_authorized": False,
            }

        except (
            ValueError,
            TypeError,
            KeyError,
            OSError,
        ) as exc:
            self._cache = None
            self._expires = 0

            raise DiscoveryError("OIDC discovery verification failed") from exc

        self._cache = result
        self._expires = now + self.ttl

        return result
