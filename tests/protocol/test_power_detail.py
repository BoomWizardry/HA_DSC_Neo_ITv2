"""Synthetic power detail cases. No captured packets or device identifiers."""

from dsc_itv2 import messages as m
import pytest


@pytest.mark.parametrize("kind", ["ac_failure", "battery_missing"])
@pytest.mark.parametrize("active", [True, False])
def test_power_detail(kind, active):
    fault = m.PowerFault[kind.upper()]
    body = bytes([1, m.POWER_SCOPE, 1, fault, 1, m.SYSTEM_AREA, int(active)])
    msg = m.decode_message(0x0823, body)
    assert msg.power_detail() == (fault, active)
    assert msg.zone_detail() is None
    assert m.encode_message(msg) == (0x0823, body)
    for invalid in (body[:-1], body + b"\x00", b""):
        assert m.decode_message(0x0823, invalid).power_detail() is None
    for offset in range(7):
        for value in range(256):
            if (
                value == body[offset]
                or (offset == 3 and value in set(m.PowerFault))
                or (offset == 6 and value in (0, 1))
            ):
                continue
            changed = body[:offset] + bytes([value]) + body[offset + 1 :]
            assert m.decode_message(0x0823, changed).power_detail() is None


def test_zone_low_battery_is_not_panel_power():
    msg = m.decode_message(0x0823, bytes([1, 1, 1, 3, 1, 17, 1]))
    assert msg.zone_detail() == (17, 3, True)
    assert msg.power_detail() is None
