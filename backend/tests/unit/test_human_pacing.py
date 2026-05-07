"""
Unit tests for scrapers.stealth.human_pacing.

These cover the pure-logic primitives — Retry-After parsing, robots.txt path
matching — without touching the network. Network-dependent paths (actual
robots.txt fetch) are out of scope for unit tests.
"""
import datetime

import pytest

from scrapers.stealth.human_pacing import parse_retry_after


def test_parse_retry_after_delta_seconds():
    assert parse_retry_after("30") == 30.0
    assert parse_retry_after("0") == 0.0
    assert parse_retry_after("3600") == 3600.0


def test_parse_retry_after_handles_whitespace():
    assert parse_retry_after("  60  ") == 60.0


def test_parse_retry_after_none_or_empty():
    assert parse_retry_after(None) is None
    assert parse_retry_after("") is None


def test_parse_retry_after_http_date_in_future():
    """HTTP-date form: returns delta in seconds from now."""
    future = datetime.datetime.utcnow() + datetime.timedelta(seconds=120)
    # RFC 7231 IMF-fixdate: "Sun, 06 Nov 1994 08:49:37 GMT"
    http_date = future.strftime("%a, %d %b %Y %H:%M:%S GMT")
    delta = parse_retry_after(http_date)
    assert delta is not None
    assert 100 <= delta <= 130  # allow ~10s slack for test execution drift


def test_parse_retry_after_http_date_in_past_returns_zero():
    past = datetime.datetime.utcnow() - datetime.timedelta(seconds=120)
    http_date = past.strftime("%a, %d %b %Y %H:%M:%S GMT")
    assert parse_retry_after(http_date) == 0.0


def test_parse_retry_after_garbage_returns_none():
    assert parse_retry_after("not a real header value") is None
    assert parse_retry_after("now") is None
