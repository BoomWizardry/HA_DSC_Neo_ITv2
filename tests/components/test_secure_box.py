"""Secure snapshots: the codes are encrypted with both codes."""

from __future__ import annotations

import json

import pytest

from custom_components.dsc_neo_itv2 import secure_box
from custom_components.dsc_neo_itv2.secure_box import WrongCodes, open_box, seal


@pytest.fixture(autouse=True)
def fast_scrypt(monkeypatch):
    monkeypatch.setattr(secure_box, "SCRYPT_N", 2**10)


def test_round_trip_needs_both_codes():
    box = seal("55555555", "2468", {"codes": [{"key": "master_code", "value": "24685555"}]})

    assert "24685555" not in json.dumps(box)
    assert open_box("55555555", "2468", box) == {
        "codes": [{"key": "master_code", "value": "24685555"}]}
    for installer, master in (("55555555", "2469"), ("55555556", "2468"), ("", "")):
        with pytest.raises(WrongCodes):
            open_box(installer, master, box)


def test_every_seal_is_different():
    a = seal("1", "2", {"x": 1})
    b = seal("1", "2", {"x": 1})
    assert a["data"] != b["data"] and a["kdf"]["salt"] != b["kdf"]["salt"]


def test_a_damaged_box_does_not_open():
    box = seal("1", "2", {"x": 1})
    with pytest.raises(WrongCodes):
        open_box("1", "2", {**box, "data": box["data"][:-4] + "AAAA"})
    with pytest.raises(WrongCodes):
        open_box("1", "2", {"format": "other"})
