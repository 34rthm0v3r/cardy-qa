"""Loopback helpers for testing transport failures independently of LEAVE."""

import socket
import struct
import sys
import time

from cardy.networking.client import CardyClient
from cardy.protocol.framing import FrameReader
from cardy.protocol.messages import MessageType, WireMessage, parse_message


def wait_for_lobby(client: CardyClient, size: int) -> None:
    """Consume initial snapshots through the expected join on this connection."""
    deadline = time.monotonic() + 3
    while (remaining := deadline - time.monotonic()) > 0:
        msg = client.receive(timeout=remaining)
        assert msg is not None, f"No lobby update for {client.player_id}"
        assert msg.type is MessageType.LOBBY_UPDATE, msg
        if len(msg.payload["players"]) == size:
            return
    raise AssertionError(f"{client.player_id} never saw {size} players")


def enable_reset_on_close(sock: socket.socket) -> None:
    fmt = "HH" if sys.platform == "win32" else "ii"
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack(fmt, 1, 0))


def drop_transport(client: CardyClient) -> None:
    """Unblock the client's reader and send EOF without a protocol LEAVE."""
    sock = client._sock
    assert sock is not None
    sock.shutdown(socket.SHUT_RDWR)


class ResetClient(CardyClient):
    """Read synchronously so close with zero linger emits RST immediately.

    A blocking recv in another thread can keep the socket open on Linux.
    Reuse the real handshake, framing and writes, but read on the test thread.
    """

    def _recv_loop(self, sock: socket.socket, reader: FrameReader) -> None:
        # No background reader for this peer.
        return

    def receive(self, timeout: float | None = None) -> WireMessage | None:
        sock = self._sock
        assert sock is not None and self._reader is not None
        sock.settimeout(timeout)
        try:
            raw = self._reader.recv_message(sock)
        except (TimeoutError, BlockingIOError):
            return None
        finally:
            sock.settimeout(None)
        assert raw is not None, "Peer closed before the expected reset"
        return parse_message(raw)

    def reset_connection(self) -> None:
        sock = self._sock
        assert sock is not None
        enable_reset_on_close(sock)
        sock.close()
        self._mark_disconnected(sock)
