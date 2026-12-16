import pytest

from orchestration.render_oidc_discovery import (
    DiscoveryError,
    OIDCDiscovery,
)

ISSUER = "https://issuer.example"


def metadata(
    issuer=ISSUER,
    jwks_uri="https://issuer.example/keys",
):
    return {
        "issuer": issuer,
        "jwks_uri": jwks_uri,
    }


def discovery(response, ttl=300):

    return OIDCDiscovery(
        ISSUER,
        ttl=ttl,
        transport=lambda url: response,
    )


def test_valid_discovery():

    result = discovery(metadata()).discover()

    assert result["verified"] is True


def test_issuer_mismatch_rejected():

    service = discovery(metadata(issuer="https://other.example"))

    with pytest.raises(DiscoveryError):
        service.discover()


def test_http_issuer_rejected():

    with pytest.raises(DiscoveryError):
        OIDCDiscovery("http://issuer.example")


def test_http_jwks_rejected():

    service = discovery(metadata(jwks_uri="http://issuer.example/keys"))

    with pytest.raises(DiscoveryError):
        service.discover()


def test_cross_origin_jwks_rejected():

    service = discovery(metadata(jwks_uri="https://other.example/keys"))

    with pytest.raises(DiscoveryError):
        service.discover()


def test_discovery_cache():

    calls = []

    def transport(url):
        calls.append(url)
        return metadata()

    service = OIDCDiscovery(
        ISSUER,
        transport=transport,
    )

    service.discover()
    service.discover()

    assert len(calls) == 1


def test_metadata_tampering_rejected():

    service = discovery(
        {
            "issuer": ISSUER,
            "jwks_uri": "https://attacker.example/keys",
        }
    )

    with pytest.raises(DiscoveryError):
        service.discover()


def test_discovery_never_authorizes():

    result = discovery(metadata()).discover()

    assert result["production_authorized"] is False
