"""Offline enrollment comparisons during full reads. All records are synthetic."""

import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.helpers import issue_registry as ir
import pytest

from custom_components.dsc_neo_itv2 import async_remove_entry
from custom_components.dsc_neo_itv2 import coordinator as dsc
from custom_components.dsc_neo_itv2.binary_sensor import DscNeoZoneEntity
from custom_components.dsc_neo_itv2.const import DOMAIN
from custom_components.dsc_neo_itv2.diagnostics import async_get_config_entry_diagnostics

EMPTY = bytes(8)
ORIGINAL = (101).to_bytes(2, "little") + b"SAMPLE"
SAME_FAMILY = ORIGINAL[:-1] + b"X"
OTHER_FAMILY = (140).to_bytes(2, "little") + ORIGINAL[2:]


@pytest.fixture
def make_panel(hass):
    """Use a fresh coordinator and in-memory store for each simulated restart."""

    def create(snapshot=None):
        panel = dsc.DscNeoCoordinator(hass, "test", Mock(), "127.0.0.1", 0)
        panel.installer_code = "1234"
        panel._store = AsyncMock()
        if snapshot is not None:
            panel._apply_cached_config(dsc.CachedPanelConfig.from_dict(snapshot))
        return panel

    with (
        patch.object(dsc, "PanelConfigStore"),
        patch.object(dsc, "async_dispatcher_send"),
        patch.object(dsc, "refresh_child"),
        patch.object(dsc.DscNeoCoordinator, "async_prune_stale_entities"),
        patch.object(dsc.asyncio, "sleep"),
    ):
        yield create


async def refresh(panel, *records, complete=True):
    """Reply through the actual section handler. None simulates a timeout."""
    queried = []
    entries = []
    panel.max_zones = len(records)
    panel.max_partitions = 1

    async def send(message):
        if isinstance(message, dsc.ConfigurationEnter):
            entries.append(message)
        if not isinstance(message, dsc.SectionRead):
            return
        address = message.section_address
        if address[0] == 804:
            zone = address[2]
            assert address == (804, 0, zone) and message.count == 1
            queried.append(zone)
            data = records[zone - 1]
            if data is None:
                panel._section_waiters[address].set_exception(TimeoutError())
                return
        elif address == (201, 1) and not complete:
            return
        else:
            data = bytes([{1: 3, 200: 1, 201: 3}.get(address[0], 0)])
        panel._handle_section_read_response(
            dsc.SectionReadResponse(section_address=address, section_data=data)
        )

    conn = panel._active_conn = SimpleNamespace(is_open=True, send_message=send)
    await panel._reload_pull(conn, panel._reload_id)
    assert panel.reload_status == ("completed" if complete else "failed")
    assert len(entries) == 1
    last = records.index(None) + 1 if None in records else len(records)
    assert queried == list(range(1, last + 1))
    assert not panel._section_waiters


def snapshot(panel):
    return json.loads(json.dumps(panel._store.async_save.await_args.args[0].to_dict()))


def identity(panel):
    entity = DscNeoZoneEntity(panel, SimpleNamespace(entry_id="test"), 1)
    info = entity.device_info
    if hasattr(info, "as_dict"):
        info = info.as_dict()
    return entity.unique_id, info["identifiers"]


@pytest.mark.parametrize(
    ("before", "after", "changed"),
    [
        (ORIGINAL, ORIGINAL, False),
        (ORIGINAL, SAME_FAMILY, True),
        (ORIGINAL, OTHER_FAMILY, True),
        (ORIGINAL, EMPTY, True),
        (EMPTY, ORIGINAL, True),
        (EMPTY, EMPTY, False),
    ],
    ids=["stable", "same-family", "different-family", "cleared", "enrolled", "still-empty"],
)
async def test_compare_after_restart(make_panel, before, after, changed):
    panel = make_panel()
    await refresh(panel, before)
    original_identity = identity(panel)
    restored = make_panel(snapshot(panel))
    await refresh(restored, after)
    assert identity(restored) == original_identity
    assert restored.enrollment_changed.get(1) is changed
    await refresh(restored, after)
    assert restored.enrollment_changed.get(1) is False


async def test_legacy_prefix_alone_cannot_establish_change(make_panel):
    panel = make_panel({"zone_definitions": {"1": 3}, "wireless_prefixes": {"1": "140"}})
    await refresh(panel, ORIGINAL)
    assert panel.enrollment_changed.get(1) is None


@pytest.mark.parametrize(
    "bad",
    [None, b"", bytes(7), bytes(9), bytes(7) + b"X"],
    ids=["timeout", "missing-data", "short", "long", "invalid-prefix"],
)
async def test_unknown_preserves_last_confirmed_comparison(make_panel, bad):
    panel = make_panel()
    await refresh(panel, ORIGINAL, OTHER_FAMILY)
    await refresh(panel, bad, SAME_FAMILY)
    assert 1 not in panel.wireless_prefixes
    if bad is None:
        assert 2 not in panel.wireless_prefixes
    restored = make_panel(snapshot(panel))
    await refresh(restored, SAME_FAMILY, OTHER_FAMILY)
    assert panel.enrollment_changed.get(1) is None
    assert restored.enrollment_changed.get(1) is True
    if bad is None:
        # The second slot was never queried during the interrupted pass.
        assert panel.enrollment_changed.get(2) is None
        assert restored.enrollment_changed.get(2) is False


async def test_incomplete_map_cannot_advance_comparison(make_panel):
    panel = make_panel()
    await refresh(panel, ORIGINAL)
    await refresh(panel, OTHER_FAMILY, complete=False)
    assert panel._store.async_save.await_count == 1
    assert panel.wireless_prefixes == {1: "101"}
    assert panel.enrollment_changed.get(1) is None
    await refresh(panel, OTHER_FAMILY)
    assert panel.enrollment_changed.get(1) is True


async def test_private_record_stays_out_of_exports_and_cache(make_panel, caplog):
    panel = make_panel()
    with caplog.at_level(logging.DEBUG):
        await refresh(panel, ORIGINAL)
        await refresh(panel, SAME_FAMILY)
    entry = SimpleNamespace(version=1, runtime_data=panel)
    diagnostics = await async_get_config_entry_diagnostics(panel.hass, entry)
    output = json.dumps([snapshot(panel), diagnostics]) + caplog.text
    for record in (ORIGINAL, SAME_FAMILY):
        assert record[2:].decode() not in output
        assert record.hex() not in output.lower()
        assert record.hex(" ") not in output.lower()


async def test_same_family_change_survives_serialization(make_panel):
    """The cache must distinguish two records even when the family stays the same."""
    panel = make_panel()
    await refresh(panel, ORIGINAL)
    before = snapshot(panel)
    await refresh(panel, SAME_FAMILY)
    after = snapshot(panel)
    assert before["wireless_prefixes"] == after["wireless_prefixes"] == {"1": "101"}
    for data in (before, after):
        data.pop("fetched_at", None)
    assert before != after


async def test_failed_reload_clears_previous_result_only(make_panel):
    panel = make_panel()
    panel.zones[1] = dsc.ZoneState(number=1)
    entity = DscNeoZoneEntity(panel, SimpleNamespace(entry_id="test"), 1)
    await refresh(panel, ORIGINAL)
    assert entity.extra_state_attributes["wireless_enrollment_changed"] is None
    await refresh(panel, SAME_FAMILY)
    assert entity.extra_state_attributes["wireless_enrollment_changed"] is True
    await refresh(panel, ORIGINAL, complete=False)
    assert entity.extra_state_attributes["wireless_enrollment_changed"] is None
    await refresh(panel, SAME_FAMILY)
    assert entity.extra_state_attributes["wireless_enrollment_changed"] is False


@pytest.mark.parametrize("invalid", [None, [], {"1": 123}, {"1": "xx" * 48}, {"1": "ab" * 47}])
async def test_invalid_fingerprint_starts_a_new_baseline(make_panel, invalid):
    panel = make_panel({"zone_definitions": {"1": 3}, "enrollment_fingerprints": invalid})
    await refresh(panel, ORIGINAL)
    assert panel.enrollment_changed.get(1) is None


async def test_comparison_history_is_private_and_slot_specific(make_panel, caplog):
    panel = make_panel()
    with caplog.at_level(logging.DEBUG):
        await refresh(panel, ORIGINAL, ORIGINAL)
        await refresh(panel, SAME_FAMILY, SAME_FAMILY)
    cached = snapshot(panel)
    fingerprints = cached["enrollment_fingerprints"]
    assert fingerprints["1"] != fingerprints["2"]
    entry = SimpleNamespace(version=1, runtime_data=panel, entry_id="test")
    panel.zones[1] = dsc.ZoneState(number=1)
    attrs = DscNeoZoneEntity(panel, entry, 1).extra_state_attributes
    diagnostics = await async_get_config_entry_diagnostics(panel.hass, entry)
    public = json.dumps([attrs, diagnostics]) + caplog.text
    for value in fingerprints.values():
        assert value[:32] not in public
        assert value[32:] not in public
    restored = make_panel(cached)
    assert not restored.enrollment_changed
    await refresh(restored, SAME_FAMILY, SAME_FAMILY)
    assert restored.enrollment_changed == {1: False, 2: False}


def enrollment_notices(hass):
    return [
        issue
        for issue in ir.async_get(hass).issues.values()
        if issue.domain == DOMAIN and issue.translation_key == "wireless_enrollment_changed"
    ]


async def test_notice_only_for_confirmed_change(hass, make_panel):
    panel = make_panel()
    await refresh(panel, ORIGINAL, ORIGINAL)
    await refresh(panel, SAME_FAMILY, SAME_FAMILY, complete=False)
    await refresh(panel, None, SAME_FAMILY)
    await refresh(panel, b"bad", ORIGINAL)
    assert not enrollment_notices(hass)
    await refresh(panel, SAME_FAMILY, ORIGINAL)
    (notice,) = enrollment_notices(hass)
    assert notice.translation_placeholders == {"zone": "1"}
    assert notice.severity == ir.IssueSeverity.WARNING
    assert notice.is_persistent and not notice.is_fixable
    assert notice.data is None
    ir.async_ignore_issue(hass, DOMAIN, notice.issue_id, True)
    restored = make_panel(snapshot(panel))
    await refresh(restored, SAME_FAMILY, ORIGINAL)
    await refresh(restored, None, OTHER_FAMILY)
    (ignored,) = enrollment_notices(hass)
    assert ignored.dismissed_version is not None
    await refresh(restored, EMPTY, ORIGINAL)
    (updated,) = enrollment_notices(hass)
    assert updated.issue_id == notice.issue_id
    assert updated.dismissed_version is None


async def test_notices_scoped_to_entry_and_zone(hass, make_panel):
    first, second = make_panel(), make_panel()
    second.entry_id = "other"
    for panel in (first, second):
        await refresh(panel, ORIGINAL, ORIGINAL)
        await refresh(panel, OTHER_FAMILY, EMPTY)
    assert len(enrollment_notices(hass)) == 4
    await async_remove_entry(hass, SimpleNamespace(entry_id=first.entry_id))
    remaining = enrollment_notices(hass)
    assert len(remaining) == 2
    assert all(issue.issue_id.startswith("other_") for issue in remaining)
    await async_remove_entry(hass, SimpleNamespace(entry_id=second.entry_id))
    assert not enrollment_notices(hass)
