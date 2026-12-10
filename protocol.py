"""
Shared wire-protocol helpers for the poker client and server.

Framing: every message is one UTF-8 JSON object followed by a
single LF byte ("\n"). The receiver buffers raw bytes and only
decodes a message once its terminating newline has arrived, so
messages split across, or packed into, TCP chunks are handled.
"""

import argparse
import json
import socket
import time


# Ports below 1024 need root; 65535 is the TCP maximum.
MIN_PORT = 1024
MAX_PORT = 65535


VALID_CLIENT_MESSAGES = {
    "CONNECT",
    "ACTION",
    "DISCONNECT"
}

# Messages the server sends. Listed here so both programs and
# the protocol document agree on the names.
SERVER_MESSAGES = {
    "LOBBY_WAIT",
    "GAME_START",
    "HAND",
    "STATE_UPDATE",
    "STATE_RESUME",
    "ROUND_OVER",
    "GAME_OVER",
    "ERROR"
}

# Connection status values reported in "player_status".
CONNECTED = "CONNECTED"
TEMPORARILY_DISCONNECTED = "TEMPORARILY_DISCONNECTED"

# TCP keepalive tuning: start probing after 10 s of silence,
# probe every 5 s, give up after 3 missed probes. A peer whose
# link silently died is then noticed in about 25 s instead of
# the OS default of roughly two hours.
KEEPALIVE_IDLE = 10
KEEPALIVE_INTERVAL = 5
KEEPALIVE_COUNT = 3

# Placeholder produced by receive_messages() for an unparseable line.
MALFORMED = "MALFORMED"

VALID_ACTIONS = {
    "CHECK",
    "BET",
    "CALL",
    "FOLD",
    "DRAW",
    "ALL_IN"
}


def port_number(text):
    """
    argparse type for -p: accept an integer from MIN_PORT
    through MAX_PORT, otherwise report a readable usage error.
    """

    try:
        port = int(text)

    except ValueError:
        raise argparse.ArgumentTypeError(
            f"port must be a number, got '{text}'"
        )

    if port < MIN_PORT or port > MAX_PORT:
        raise argparse.ArgumentTypeError(
            f"port must be between {MIN_PORT} and {MAX_PORT}, "
            f"got {port}"
        )

    return port


def tune_socket(sock):
    """
    Socket options shared by client and server.

    TCP_NODELAY turns off Nagle's algorithm. Game messages are
    small and interactive; under 100 ms+ of injected latency,
    Nagle plus delayed ACKs would add a full extra RTT before
    a queued message goes out.

    SO_KEEPALIVE (with the Linux/macOS tuning knobs when the
    platform has them) lets the OS detect a peer that vanished
    without sending FIN or RST, e.g. a CML link taken down.
    """

    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)

    options = (
        # macOS names the idle option TCP_KEEPALIVE.
        ("TCP_KEEPIDLE", KEEPALIVE_IDLE),
        ("TCP_KEEPALIVE", KEEPALIVE_IDLE),
        ("TCP_KEEPINTVL", KEEPALIVE_INTERVAL),
        ("TCP_KEEPCNT", KEEPALIVE_COUNT)
    )

    for name, value in options:
        option = getattr(socket, name, None)

        if option is None:
            continue

        try:
            sock.setsockopt(socket.IPPROTO_TCP, option, value)

        except OSError:
            # Not supported on this platform; the default
            # keepalive timing still applies.
            pass


def create_message(msg_type, player_id, payload=None):
    """
    Build a message dictionary with the common envelope fields.
    """

    if payload is None:
        payload = {}

    return {
        "msg_type": msg_type,
        "player_id": player_id,
        "payload": payload,
        "timestamp": int(time.time())
    }


def send_message(sock, message):
    """
    Convert a Python dictionary into newline-delimited JSON
    and send it through the TCP connection.
    """
    data = json.dumps(message) + "\n"
    sock.sendall(data.encode("utf-8"))


def receive_messages(sock, buffer=b""):
    """
    Receive TCP data and extract all complete newline-delimited
    JSON messages.

    The buffer holds raw bytes so a multi-byte UTF-8 character
    split across two recv() calls is decoded only once complete.

    Returns:
        messages  - list of complete decoded messages
        buffer    - incomplete data that must be saved
        connected - False when TCP EOF occurs
    """

    data = sock.recv(4096)

    # TCP EOF
    if not data:
        return [], buffer, False

    buffer += data

    messages = []

    # There may be multiple messages in one recv()
    while b"\n" in buffer:
        line, buffer = buffer.split(b"\n", 1)

        if not line.strip():
            continue

        try:
            message = json.loads(line.decode("utf-8"))
            messages.append(message)

        except (json.JSONDecodeError, UnicodeDecodeError):
            messages.append({
                "msg_type": MALFORMED
            })

    return messages, buffer, True


def validate_message(message):
    """
    Validate the common message structure.
    """

    if not isinstance(message, dict):
        return False, "INVALID_SCHEMA"

    if message.get("msg_type") == MALFORMED:
        return False, "MALFORMED_JSON"

    required = {
        "msg_type",
        "player_id",
        "payload",
        "timestamp"
    }

    if not required.issubset(message):
        return False, "INVALID_SCHEMA"

    if not isinstance(message["msg_type"], str):
        return False, "INVALID_SCHEMA"

    if not isinstance(message["player_id"], str):
        return False, "INVALID_SCHEMA"

    if not isinstance(message["payload"], dict):
        return False, "INVALID_SCHEMA"

    if not isinstance(message["timestamp"], int):
        return False, "INVALID_SCHEMA"

    if message["msg_type"] not in VALID_CLIENT_MESSAGES:
        return False, "UNKNOWN_MESSAGE"

    return True, None


def validate_action(payload):
    """
    Validate the payload of an ACTION message.
    """

    if "action" not in payload:
        return False, "INVALID_ACTION"

    action = payload["action"]

    if action not in VALID_ACTIONS:
        return False, "INVALID_ACTION"

    # BET requires a positive integer amount.
    if action == "BET":
        amount = payload.get("amount")

        # bool is a subclass of int, so reject it explicitly.
        if not isinstance(amount, int) or isinstance(amount, bool):
            return False, "INVALID_BET"

        if amount <= 0:
            return False, "INVALID_BET"

    # DRAW requires unique card indexes from 0 through 4.
    if action == "DRAW":
        cards = payload.get("cards")

        if not isinstance(cards, list):
            return False, "INVALID_CARD_INDEX"

        for index in cards:
            if not isinstance(index, int) or isinstance(index, bool):
                return False, "INVALID_CARD_INDEX"

            if index < 0 or index > 4:
                return False, "INVALID_CARD_INDEX"

        # Checked after the type loop: set() fails on unhashable items.
        if len(cards) != len(set(cards)):
            return False, "INVALID_CARD_INDEX"

    return True, None
