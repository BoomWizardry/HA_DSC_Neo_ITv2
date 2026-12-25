"""Check suite markers when pytest collects multiple directories together."""

from pathlib import Path

import pytest


def test_suite_markers_match_test_directories(request: pytest.FixtureRequest) -> None:
    tests = Path(__file__).parent
    for item in request.session.items:
        expected = set()
        if item.path.is_relative_to(tests / "components"):
            expected.add("ha")
        elif item.path.is_relative_to(tests / "protocol"):
            expected.add("protocol")

        actual = {mark.name for mark in item.iter_markers()} & {"ha", "protocol"}
        assert actual == expected, item.nodeid
