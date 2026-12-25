"""Protocol-layer tests: pure functions over bytes, no Home Assistant."""

from __future__ import annotations

import pytest


def pytest_itemcollected(item: pytest.Item) -> None:
    """Mark only items collected under this directory."""
    item.add_marker(pytest.mark.protocol)
