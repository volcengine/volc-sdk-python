# coding: utf-8
from collections import OrderedDict

from volcengine.Credentials import Credentials
from volcengine.auth.SignerV4 import SignerV4
from volcengine.base.Request import Request


def signed_request(headers):
    request = Request()
    request.method = "POST"
    request.host = "example.com"
    request.path = "/"
    request.query = OrderedDict()
    request.headers = OrderedDict(headers)
    request.body = "a=1"
    credentials = Credentials("ak", "sk", "service", "cn-beijing", "")
    SignerV4.sign(request, credentials)
    return request


def test_lowercase_headers_are_signed():
    request = signed_request([
        ("host", "example.com"),
        ("content-type", "application/json"),
        ("x-custom", "value"),
    ])
    authorization = request.headers["Authorization"]
    assert "SignedHeaders=content-type;host;x-content-sha256;x-custom;x-date" in authorization
    # the existing content-type is kept, no second one is added
    assert request.headers["content-type"] == "application/json"
    assert "Content-Type" not in request.headers


def test_ipv6_host_with_default_port():
    request = signed_request([("Host", "[::1]:443")])
    assert "SignedHeaders=content-type;host;" in request.headers["Authorization"]


def test_canonical_host_value_for_ipv6():
    # Recompute through the canonical request builder directly so the
    # signed host value itself is checked, not only the header list.
    from volcengine.auth.MetaData import MetaData

    def canonical_hash(host):
        request = Request()
        request.method = "GET"
        request.path = "/"
        request.query = OrderedDict()
        request.headers = OrderedDict([("host", host)])
        request.body = ""
        return SignerV4.hashed_canonical_request_v4(request, MetaData())

    assert canonical_hash("[::1]:443") == canonical_hash("[::1]")
    assert canonical_hash("example.com:80") == canonical_hash("example.com")
    assert canonical_hash("example.com:8080") != canonical_hash("example.com")
