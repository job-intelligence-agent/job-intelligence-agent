"""
Unit tests for the dedup hashing helpers in services.deduplicator.

The hashing functions are pure — same input must always produce the same
hash, and minor whitespace / case differences must collapse to the same hash.
"""
from services.deduplicator import (
    content_hash, exact_hash, identity_hash, _norm,
)


def test_norm_collapses_whitespace_and_case():
    assert _norm("Cyber  Security  Engineer") == "cyber security engineer"
    assert _norm("  TRIM ME  ") == "trim me"
    assert _norm("MIXED Case") == "mixed case"


def test_exact_hash_is_deterministic():
    h1 = exact_hash("Stripe", "Security Engineer", "We're hiring...")
    h2 = exact_hash("Stripe", "Security Engineer", "We're hiring...")
    assert h1 == h2
    assert len(h1) == 64  # SHA-256 hex


def test_exact_hash_normalizes_whitespace():
    h1 = exact_hash("Stripe ", "Security  Engineer", "Description")
    h2 = exact_hash("STRIPE", "security engineer", "Description")
    assert h1 == h2


def test_exact_hash_differs_on_description_change():
    h1 = exact_hash("Stripe", "Security Engineer", "Description A")
    h2 = exact_hash("Stripe", "Security Engineer", "Description B")
    assert h1 != h2


def test_identity_hash_ignores_description():
    """identity_hash = company + title only; description doesn't change it."""
    h1 = identity_hash("Stripe", "Security Engineer")
    h2 = identity_hash("Stripe", "Security Engineer")
    assert h1 == h2
    # Even though exact_hash differs, identity_hash matches
    e1 = exact_hash("Stripe", "Security Engineer", "Description A")
    e2 = exact_hash("Stripe", "Security Engineer", "Description B")
    assert e1 != e2
    assert h1 == h2  # identity is description-independent


def test_identity_hash_differs_on_company_change():
    h1 = identity_hash("Stripe", "Security Engineer")
    h2 = identity_hash("Cloudflare", "Security Engineer")
    assert h1 != h2


def test_content_hash_is_alias_of_exact_hash():
    """content_hash is kept as a backward-compat alias."""
    eh = exact_hash("Stripe", "Security Engineer", "Description")
    ch = content_hash("Stripe", "Security Engineer", "Description")
    assert eh == ch
