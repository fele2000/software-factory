"""Metrics tests. Uses saved sample GitHub API responses only, no network."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import metrics  # noqa: E402

FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def load_fixture(name):
    with open(os.path.join(FIXTURES_DIR, name)) as handle:
        return json.load(handle)


class FilterNonPrIssuesTest(unittest.TestCase):
    def test_drops_pull_requests(self):
        issues = load_fixture("issues_sample.json")
        filtered = metrics.filter_non_pr_issues(issues)
        self.assertEqual({issue["number"] for issue in filtered}, {10, 11, 12})


class ExtractLabelEventsTest(unittest.TestCase):
    def test_keeps_only_labeled_events_in_order(self):
        events = load_fixture("events_11.json")
        labeled = metrics.extract_label_events(events)
        self.assertEqual(
            [name for name, _ in labeled],
            ["Building", "Stuck", "Waiting for you", "Building", "Your QA"],
        )


class ComputeIssueMetricsTest(unittest.TestCase):
    def test_issue_never_building_is_excluded(self):
        labeled = metrics.extract_label_events(load_fixture("events_10.json"))
        self.assertIsNone(metrics.compute_issue_metrics(labeled))

    def test_issue_with_stuck_then_rebuild(self):
        labeled = metrics.extract_label_events(load_fixture("events_11.json"))
        result = metrics.compute_issue_metrics(labeled)
        self.assertEqual(result["build_count"], 2)
        self.assertEqual(result["stuck_count"], 1)
        self.assertEqual(result["waiting_count"], 1)
        self.assertFalse(result["first_build_reached_qa"])
        self.assertEqual(result["durations"], [60, 30])

    def test_issue_straight_to_qa(self):
        labeled = metrics.extract_label_events(load_fixture("events_12.json"))
        result = metrics.compute_issue_metrics(labeled)
        self.assertEqual(result["build_count"], 1)
        self.assertEqual(result["stuck_count"], 0)
        self.assertEqual(result["waiting_count"], 0)
        self.assertTrue(result["first_build_reached_qa"])
        self.assertEqual(result["durations"], [15])

    def test_building_with_no_later_label_has_no_duration(self):
        labeled = [("Building", "2026-03-01T00:00:00Z")]
        result = metrics.compute_issue_metrics(labeled)
        self.assertEqual(result["build_count"], 1)
        self.assertFalse(result["first_build_reached_qa"])
        self.assertEqual(result["durations"], [])


class ReportFormattingTest(unittest.TestCase):
    def setUp(self):
        self.issues_with_labeled_events = [
            (number, metrics.extract_label_events(load_fixture(f"events_{number}.json")))
            for number in (10, 11, 12)
        ]

    def test_report_lines_and_totals(self):
        report = metrics.generate_report(self.issues_with_labeled_events)
        lines = report.splitlines()

        # Issue 10 never entered Building, so only 11, 12 and the totals line appear.
        self.assertEqual(len(lines), 3)
        self.assertEqual(
            lines[0],
            "#11: builds=2 stuck=1 waiting=1 first_build_to_qa=no durations_min=60,30",
        )
        self.assertEqual(
            lines[1],
            "#12: builds=1 stuck=0 waiting=0 first_build_to_qa=yes durations_min=15",
        )
        self.assertEqual(
            lines[2],
            "TOTAL: builds=3 stuck=1 waiting=1 first_build_to_qa_count=1",
        )

    def test_report_with_no_qualifying_issues(self):
        report = metrics.generate_report([(10, metrics.extract_label_events(load_fixture("events_10.json")))])
        self.assertEqual(report, "TOTAL: builds=0 stuck=0 waiting=0 first_build_to_qa_count=0")


class RequestAuthHeaderTest(unittest.TestCase):
    """GITHUB_TOKEN is optional; when set it must be sent as a Bearer header.

    urllib.request.urlopen is mocked, so this never touches the network.
    """

    class FakeResponse:
        def __init__(self, payload):
            self._payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

        def read(self):
            return json.dumps(self._payload).encode("utf-8")

    def test_no_token_means_no_auth_header(self):
        captured = {}

        def fake_urlopen(req):
            captured["headers"] = dict(req.header_items())
            return self.FakeResponse({"ok": True})

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            result = metrics._request("https://api.github.com/test")

        self.assertNotIn("Authorization", captured["headers"])
        self.assertEqual(result, {"ok": True})

    def test_token_is_sent_as_bearer_header(self):
        captured = {}

        def fake_urlopen(req):
            captured["headers"] = dict(req.header_items())
            return self.FakeResponse({"ok": True})

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            metrics._request("https://api.github.com/test", token="abc123")

        self.assertEqual(captured["headers"].get("Authorization"), "Bearer abc123")


class FetchPaginatedTest(unittest.TestCase):
    """Pagination logic exercised against a fake, in-memory paged dataset."""

    def test_stops_when_page_is_short(self):
        pages = {
            1: [{"n": 1}, {"n": 2}],
            2: [{"n": 3}],
        }

        def fake_request(url, token=None):
            page = int(url.rsplit("page=", 1)[1])
            return pages.get(page, [])

        with mock.patch.object(metrics, "_request", side_effect=fake_request):
            result = metrics.fetch_paginated("https://api.github.com/x", per_page=2)

        self.assertEqual(result, [{"n": 1}, {"n": 2}, {"n": 3}])


if __name__ == "__main__":
    unittest.main()
