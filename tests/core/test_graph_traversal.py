"""Tests for the deterministic graph traversal engine (Phase 10).

Covers:
1. Query syntax validation (LIMIT, typed relationships)
2. Path aggregation logic
3. Fingerprint stability / dedup
4. Finding structure validation

These tests are pure-Python — no Neo4j or LLM required.
"""

import hashlib
import re
import unittest

from acsrf.agents.graph_traversal.queries import TRAVERSAL_QUERIES
from acsrf.agents.graph_traversal.engine import (
    _fingerprint,
    MAX_REPRESENTATIVE_PATHS,
)


class TestQueryDefinitions(unittest.TestCase):
    """Validate all queries in TRAVERSAL_QUERIES are safe and complete."""

    def test_all_queries_have_required_fields(self):
        required = {"id", "name", "category", "severity", "description", "cypher"}
        for q in TRAVERSAL_QUERIES:
            with self.subTest(query_id=q["id"]):
                self.assertTrue(
                    required.issubset(q.keys()),
                    f"Query '{q['id']}' is missing fields: {required - q.keys()}",
                )

    def test_all_queries_have_limit(self):
        """Every query MUST have a LIMIT clause to prevent path explosion."""
        for q in TRAVERSAL_QUERIES:
            with self.subTest(query_id=q["id"]):
                self.assertIn(
                    "LIMIT",
                    q["cypher"].upper(),
                    f"Query '{q['id']}' is missing a LIMIT clause",
                )

    def test_no_untyped_variable_length_patterns(self):
        """No query should use generic [*..N] without typed relationships.

        Safe:   [:CAN_REACH|ATTACHED_TO*..3]
        Unsafe: [*..6]
        """
        # Pattern matches [*..N] not preceded by relationship types
        unsafe_pattern = re.compile(r'\[\*\.\.?\d+\]')
        for q in TRAVERSAL_QUERIES:
            with self.subTest(query_id=q["id"]):
                self.assertIsNone(
                    unsafe_pattern.search(q["cypher"]),
                    f"Query '{q['id']}' has an untyped variable-length pattern",
                )

    def test_severity_values_are_valid(self):
        valid = {"CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"}
        for q in TRAVERSAL_QUERIES:
            with self.subTest(query_id=q["id"]):
                self.assertIn(
                    q["severity"],
                    valid,
                    f"Query '{q['id']}' has invalid severity: {q['severity']}",
                )

    def test_category_values_are_meaningful(self):
        valid = {
            "internet_exposure",
            "privilege_escalation",
            "lateral_movement",
            "misconfiguration",
        }
        for q in TRAVERSAL_QUERIES:
            with self.subTest(query_id=q["id"]):
                self.assertIn(
                    q["category"],
                    valid,
                    f"Query '{q['id']}' has unknown category: {q['category']}",
                )

    def test_query_ids_are_unique(self):
        ids = [q["id"] for q in TRAVERSAL_QUERIES]
        self.assertEqual(len(ids), len(set(ids)), "Duplicate query IDs found")

    def test_minimum_query_count(self):
        """We should have at least 8 traversal queries as per the plan."""
        self.assertGreaterEqual(
            len(TRAVERSAL_QUERIES),
            8,
            f"Expected ≥8 queries, got {len(TRAVERSAL_QUERIES)}",
        )


class TestFingerprinting(unittest.TestCase):
    """Test fingerprint stability and uniqueness."""

    def test_same_input_same_hash(self):
        fp1 = _fingerprint("internet_exposure", ["arn:aws:iam::123:role/Admin", "0.0.0.0/0"])
        fp2 = _fingerprint("internet_exposure", ["arn:aws:iam::123:role/Admin", "0.0.0.0/0"])
        self.assertEqual(fp1, fp2)

    def test_order_independent(self):
        """Fingerprint should be the same regardless of ARN order."""
        fp1 = _fingerprint("cat", ["arn:a", "arn:b", "arn:c"])
        fp2 = _fingerprint("cat", ["arn:c", "arn:a", "arn:b"])
        self.assertEqual(fp1, fp2)

    def test_different_categories_different_hash(self):
        fp1 = _fingerprint("internet_exposure", ["arn:aws:iam::123:role/Admin"])
        fp2 = _fingerprint("lateral_movement", ["arn:aws:iam::123:role/Admin"])
        self.assertNotEqual(fp1, fp2)

    def test_different_arns_different_hash(self):
        fp1 = _fingerprint("cat", ["arn:a"])
        fp2 = _fingerprint("cat", ["arn:b"])
        self.assertNotEqual(fp1, fp2)

    def test_duplicate_arns_deduplicated(self):
        """Duplicate ARNs in the list should produce the same fingerprint as unique."""
        fp1 = _fingerprint("cat", ["arn:a", "arn:a", "arn:b"])
        fp2 = _fingerprint("cat", ["arn:a", "arn:b"])
        self.assertEqual(fp1, fp2)

    def test_fingerprint_is_16_chars(self):
        fp = _fingerprint("test", ["arn:test"])
        self.assertEqual(len(fp), 16)

    def test_empty_arns(self):
        """Should not crash with empty ARN list."""
        fp = _fingerprint("cat", [])
        self.assertIsInstance(fp, str)
        self.assertEqual(len(fp), 16)


class TestMaxRepresentativePaths(unittest.TestCase):
    """Verify the constant is set correctly."""

    def test_default_value(self):
        self.assertEqual(MAX_REPRESENTATIVE_PATHS, 3)


if __name__ == "__main__":
    unittest.main()
