"""The listener must stop while a panel is still connected.

Since Python 3.12.1 ``asyncio.Server.wait_closed()`` waits for every
client connection to close. Waiting for it before closing the panel's
socket deadlocked the entry's unload (seen on a live panel: the entry
stayed in ``unload_in_progress`` after saving Configure).
"""

from __future__ import annotations

import asyncio

import pytest

from custom_components.dsc_neo_itv2.dsc_itv2.server import ITv2Server
from custom_components.dsc_neo_itv2.dsc_itv2.session import ConnectionSettings

# Real loopback sockets (the HA test harness blocks sockets by default).
pytestmark = pytest.mark.usefixtures("socket_enabled")


async def test_stop_finishes_while_a_client_is_connected():
    server = ITv2Server(ConnectionSettings(), host="127.0.0.1", port=0)
    await server.start()
    reader, writer = await asyncio.open_connection("127.0.0.1", server.port)
    await asyncio.sleep(0.1)  # let the server accept the socket

    await asyncio.wait_for(server.stop(), timeout=5)

    assert not server.is_running
    # The panel's socket was closed by the server (anything it had sent
    # before, such as the first handshake packet, is read up to EOF).
    await asyncio.wait_for(reader.read(), timeout=5)
    assert reader.at_eof()
    writer.close()


async def test_stop_without_clients_still_works():
    server = ITv2Server(ConnectionSettings(), host="127.0.0.1", port=0)
    await server.start()

    await asyncio.wait_for(server.stop(), timeout=5)

    assert not server.is_running
