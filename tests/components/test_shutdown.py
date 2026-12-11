"""B13: the coordinator shuts down cleanly when Home Assistant stops."""

from __future__ import annotations

import asyncio
import logging
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant

from custom_components.dsc_neo_itv2.coordinator import DscNeoCoordinator
from custom_components.dsc_neo_itv2.dsc_itv2.session import ConnectionSettings


def _fake_server() -> MagicMock:
    server = MagicMock()
    server.start = AsyncMock()
    server.stop = AsyncMock()
    server.port = 3072

    async def connections():
        await asyncio.Event().wait()   # no panel ever dials in
        yield  # pragma: no cover

    server.connections = connections
    return server


async def test_ha_stop_runs_async_stop_on_the_event_loop(
    hass: HomeAssistant, caplog
):
    server = _fake_server()
    coordinator = DscNeoCoordinator(
        hass=hass, entry_id="test-entry", settings=ConnectionSettings(),
        host="0.0.0.0", port=3072, installer_code=None,
    )
    with patch(
        "custom_components.dsc_neo_itv2.coordinator.ITv2Server", return_value=server,
    ):
        await coordinator.async_start()

    caplog.set_level(logging.WARNING)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()

    server.stop.assert_awaited_once()
    assert coordinator._server is None
    assert coordinator._stop_event_unsub is None
    assert "thread other than the event loop" not in caplog.text
    assert "Unable to remove unknown" not in caplog.text


async def test_a_normal_unload_removes_the_stop_listener(hass: HomeAssistant):
    server = _fake_server()
    coordinator = DscNeoCoordinator(
        hass=hass, entry_id="test-entry", settings=ConnectionSettings(),
        host="0.0.0.0", port=3072, installer_code=None,
    )
    with patch(
        "custom_components.dsc_neo_itv2.coordinator.ITv2Server", return_value=server,
    ):
        await coordinator.async_start()
    await coordinator.async_stop()

    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()

    server.stop.assert_awaited_once()   # not a second time on HA stop
