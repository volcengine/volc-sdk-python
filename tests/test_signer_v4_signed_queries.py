# coding: utf-8
from collections import OrderedDict
from urllib.parse import parse_qs

from volcengine.Credentials import Credentials
from volcengine.auth.SignerV4 import SignerV4
from volcengine.base.Request import Request


def make_request():
    request = Request()
    request.method = "GET"
    request.host = "example.com"
    request.path = "/"
    request.query = OrderedDict([("Action", "ListThings")])
    return request


def test_sign_url_signed_queries_include_security_token():
    credentials = Credentials("ak", "sk", "service", "cn-beijing", "token-value")
    query = parse_qs(SignerV4.sign_url(make_request(), credentials))
    signed = query["X-SignedQueries"][0].split(";")
    assert "X-Security-Token" in signed
    assert query["X-Security-Token"] == ["token-value"]


def test_sign_url_without_token_unchanged():
    credentials = Credentials("ak", "sk", "service", "cn-beijing", "")
    query = parse_qs(SignerV4.sign_url(make_request(), credentials))
    signed = query["X-SignedQueries"][0].split(";")
    assert "X-Security-Token" not in signed
    assert "Action" in signed
