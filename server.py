"""
Authoritative two-player five-card draw poker server.

Usage:
    python3 server.py -p <port> [-g <grace_seconds>]

Listens on 0.0.0.0 so clients on any interface can connect.
Each accepted client gets its own worker thread; all shared
game state is guarded by a single lock (see
sprint_2_concurrency.md).
"""

import argparse
import socket
import threading
import time

from protocol import (
    port_number,
    create_message,
    send_message,
    receive_messages,
    validate_message,
    validate_action,
    tune_socket,
    CONNECTED,
    TEMPORARILY_DISCONNECTED
)

from game import (
    PokerGame,
    STARTING_CHIPS,
    hand_name,
    other_player
)


# Bind to every interface; the port comes from -p.
HOST = "0.0.0.0"

# Bounds how long a sendall() can block while game_lock is held.
# A recv() that hits this timeout is just an idle wake-up.
SOCKET_TIMEOUT = 30

# How often the accept loop wakes up to check for game over.
ACCEPT_TIMEOUT = 1.0

# How long shutdown waits for clients to close on their own.
SHUTDOWN_GRACE = 5

# How long a player who drops mid-match has to reconnect
# before they forfeit. Overridden by -g on the command line.
RECONNECT_TIMEOUT = 60

# How often the server logs the remaining grace time while a
# player is TEMPORARILY_DISCONNECTED.
GRACE_LOG_INTERVAL = 15


# --------------------------------------------------
# SERVER SOCKET
# --------------------------------------------------

server_socket = socket.socket(
    socket.AF_INET,
    socket.SOCK_STREAM
)

server_socket.setsockopt(
    socket.SOL_SOCKET,
    socket.SO_REUSEADDR,
    1
)


# --------------------------------------------------
# SHARED SERVER STATE
#
# Everything in this section is protected by game_lock.
# Functions ending in _locked, and every helper below that
# sends or touches the game, expect the caller to hold it.
# Only the entry points (accept loop, process_message,
# handle_disconnect, shutdown) acquire it.
# --------------------------------------------------

# Connected sockets by role.
players = {}

# (name, ip) of each seated player. Kept after a player drops
# mid-match so they can reclaim their seat.
identities = {}

# Players who dropped mid-match (TEMPORARILY_DISCONNECTED):
# role -> time.monotonic() deadline for reconnecting.
reconnect_deadlines = {}

# role -> monotonic time of the last grace-period log line.
grace_logged = {}

worker_threads = []

game = PokerGame(
    max_rounds=10
)

# Sequence number of the last STATE_UPDATE sent.
state_seq = 0

game_lock = threading.Lock()

# Worker threads log concurrently; this keeps each console
# line whole instead of interleaving characters.
print_lock = threading.Lock()


def log(*args):
    """Thread-safe print for server console messages."""

    with print_lock:
        print(*args, flush=True)


game_over_event = threading.Event()


# --------------------------------------------------
# MESSAGE HELPERS (caller holds game_lock)
# --------------------------------------------------

def send_to(player_id, message):
    """
    Send to one player. A failed send is treated as a
    disconnect of that player.
    """

    sock = players.get(
        player_id
    )

    if sock is None:
        return

    try:
        send_message(
            sock,
            message
        )

    except OSError:
        _disconnect_locked(
            player_id,
            sock
        )


def send_error(sock, code, text):

    message = create_message(
        "ERROR",
        "SERVER",
        {
            "code": code,
            "message": text
        }
    )

    try:
        send_message(
            sock,
            message
        )

    except OSError:
        # The worker's recv() loop will see the failure too.
        pass


def broadcast(message):
    """
    Send a message to every connected player.
    """

    dead_players = []

    # Snapshot so a disconnect below cannot change the dict
    # while we iterate.
    for player_id, sock in list(players.items()):

        try:
            send_message(
                sock,
                message
            )

        except OSError:
            # BrokenPipeError, ConnectionResetError,
            # ConnectionAbortedError and TimeoutError
            # are all subclasses of OSError.
            dead_players.append(
                (player_id, sock)
            )

    for player_id, sock in dead_players:
        _disconnect_locked(
            player_id,
            sock
        )


def player_status(player_id):

    if player_id in players:
        return CONNECTED

    if player_id in reconnect_deadlines:
        return TEMPORARILY_DISCONNECTED

    return "EMPTY"


def grace_remaining(player_id):

    deadline = reconnect_deadlines.get(player_id)

    if deadline is None:
        return None

    return max(0, int(deadline - time.monotonic()))


def state_payload(last_action):
    """
    Public game state plus connection status. "paused" is true
    while either seat is TEMPORARILY_DISCONNECTED; clients do
    not prompt for a move while paused.
    """

    payload = game.public_state()

    payload["last_action"] = last_action
    payload["seq"] = state_seq
    payload["paused"] = bool(reconnect_deadlines)

    payload["player_status"] = {
        player_id: player_status(player_id)
        for player_id in ("Player_1", "Player_2")
    }

    payload["reconnect_remaining"] = {
        player_id: grace_remaining(player_id)
        for player_id in reconnect_deadlines
    }

    return payload


def broadcast_state(last_action=None):
    """
    Send the current public game state to both players.
    """

    global state_seq

    state_seq += 1

    message = create_message(
        "STATE_UPDATE",
        "SERVER",
        state_payload(last_action)
    )

    broadcast(message)


def describe_state():
    """One-line summary of the preserved game state for logs."""

    return (
        f"round {game.round_number}/{game.max_rounds}, "
        f"phase {game.phase}, "
        f"turn {game.active_player}, "
        f"pot {game.pot}, "
        f"chips P1={game.chips['Player_1']} "
        f"P2={game.chips['Player_2']}, "
        f"score {game.player_1_wins}-{game.player_2_wins}"
    )


def send_hand(player_id):
    """
    Send a player's private hand only to that player.
    """

    hand = game.get_hand(
        player_id
    )

    message = create_message(
        "HAND",
        "SERVER",
        {
            "cards": hand,
            "round": game.round_number
        }
    )

    send_to(
        player_id,
        message
    )


def send_all_hands():

    send_hand(
        "Player_1"
    )

    send_hand(
        "Player_2"
    )


# --------------------------------------------------
# GAME START (caller holds game_lock)
# --------------------------------------------------

def game_start_message(player_id):

    return create_message(
        "GAME_START",
        "SERVER",
        {
            "your_role": player_id,
            "opponent": other_player(player_id),
            "round": game.round_number,
            "max_rounds": game.max_rounds,
            "first_player": game.first_player,
            "starting_chips": STARTING_CHIPS
        }
    )


def start_game():

    game.start_game()

    for player_id in list(players):

        send_to(
            player_id,
            game_start_message(
                player_id
            )
        )

    send_all_hands()

    broadcast_state(
        "GAME_START"
    )


# --------------------------------------------------
# ROUND MANAGEMENT (caller holds game_lock)
# --------------------------------------------------

def end_round(winner, reason="SHOWDOWN"):

    winning_hand = None

    if reason == "SHOWDOWN":

        winner, p1_score, p2_score = game.showdown()

        if winner == "Player_1":
            winning_hand = hand_name(
                p1_score
            )

        elif winner == "Player_2":
            winning_hand = hand_name(
                p2_score
            )

    game.record_round_win(
        winner
    )

    message = create_message(
        "ROUND_OVER",
        "SERVER",
        {
            "round": game.round_number,
            "winner": winner,
            "reason": reason,
            "winning_hand": winning_hand,
            "pot": game.pot,
            "player_1_chips": game.chips["Player_1"],
            "player_2_chips": game.chips["Player_2"],
            "player_1_wins": game.player_1_wins,
            "player_2_wins": game.player_2_wins,
            "player_1_streak": game.player_1_streak,
            "player_2_streak": game.player_2_streak
        }
    )

    broadcast(message)

    # A send failure during the broadcast may already
    # have ended the match by forfeit.
    if game.state == "GAME_OVER":
        return

    over, match_winner, match_reason = (
        game.check_game_over()
    )

    if over:

        end_game(
            match_winner,
            match_reason
        )

        return

    game.next_round()

    send_all_hands()

    broadcast_state(
        "NEW_ROUND"
    )


def end_game(winner, reason):

    if game.state == "GAME_OVER":
        return

    game.state = "GAME_OVER"

    message = create_message(
        "GAME_OVER",
        "SERVER",
        {
            "winner": winner,
            "reason": reason,
            "rounds_played": game.round_number,
            "player_1_wins": game.player_1_wins,
            "player_2_wins": game.player_2_wins,
            "player_1_chips": game.chips["Player_1"],
            "player_2_chips": game.chips["Player_2"]
        }
    )

    broadcast(message)

    game_over_event.set()


# --------------------------------------------------
# PLAYER ACTIONS (caller holds game_lock)
# --------------------------------------------------

def handle_action(player_id, sock, payload):
    """
    Validate in order, and change nothing until every
    check has passed.
    """

    valid, error = validate_action(
        payload
    )

    if not valid:

        send_error(
            sock,
            error,
            "Invalid poker action."
        )

        return

    if game.state != "PLAYER_TURN":

        send_error(
            sock,
            "INVALID_STATE",
            "The game is not accepting actions."
        )

        return

    if len(players) < 2:

        send_error(
            sock,
            "GAME_PAUSED",
            "Your opponent disconnected. "
            "Waiting for them to reconnect."
        )

        return

    if player_id != game.active_player:

        send_error(
            sock,
            "OUT_OF_TURN",
            "It is not your turn."
        )

        return

    illegal = game.action_error(
        player_id,
        payload
    )

    if illegal:

        code, text = illegal

        send_error(
            sock,
            code,
            text
        )

        return

    # All checks passed: mutate, then broadcast.
    action = payload["action"]

    last_action = f"{player_id} {action}"

    if action == "BET":
        last_action += f" {payload['amount']}"

    if action == "ALL_IN":
        last_action += f" {game.all_in_amount(player_id)}"

    result = game.apply_action(
        player_id,
        payload
    )

    # Sent before any showdown so the player sees the cards
    # they drew (a draw goes straight to showdown when a
    # player is all in).
    if action == "DRAW":

        send_hand(
            player_id
        )

        # A failed send may have ended the match by forfeit.
        if game.state == "GAME_OVER":
            return

    if result == "FOLD":

        end_round(
            other_player(player_id),
            "FOLD"
        )

        return

    if result == "SHOWDOWN":

        end_round(
            None,
            "SHOWDOWN"
        )

        return

    broadcast_state(
        last_action
    )


# --------------------------------------------------
# DISCONNECT HANDLING
# --------------------------------------------------

def handle_disconnect(player_id, sock, forfeit=False, reason="EOF"):

    with game_lock:

        _disconnect_locked(
            player_id,
            sock,
            forfeit,
            reason
        )


def _disconnect_locked(player_id, sock, forfeit=False, reason="send failed"):
    """
    Remove a player's socket. Safe to call more than once for
    the same departure: only the first call does anything.

    forfeit=True (the player sent DISCONNECT) ends the match.
    Otherwise a mid-match drop pauses the game and holds the
    seat for RECONNECT_TIMEOUT seconds.
    """

    # Also ignores a stale socket whose seat was already
    # reclaimed by a reconnect.
    if players.get(player_id) is not sock:
        return

    log(
        f"[DISCONNECT] {player_id} ({identities.get(player_id, ('?',))[0]})"
        f" dropped: {reason}"
    )

    players.pop(
        player_id
    )

    try:
        sock.close()

    except OSError:
        pass

    if game.state == "WAITING_FOR_PLAYERS":

        # Lobby: free the seat for anyone.
        identities.pop(
            player_id,
            None
        )

        return

    if game.state == "GAME_OVER":
        return

    opponent = other_player(
        player_id
    )

    if forfeit:

        end_game(
            opponent,
            "FORFEIT"
        )

        return

    # Keep the game object exactly as it is: nothing about the
    # hands, pot, chips, scores or turn changes while paused.
    reconnect_deadlines[player_id] = (
        time.monotonic() + RECONNECT_TIMEOUT
    )

    grace_logged[player_id] = time.monotonic()

    log(
        f"[STATE] {player_id} marked {TEMPORARILY_DISCONNECTED}. "
        f"Game state preserved in memory: {describe_state()}"
    )

    log(
        f"[STATE] Holding seat for {RECONNECT_TIMEOUT}s grace period. "
        f"Game paused until {player_id} reconnects."
    )

    if opponent in players:

        broadcast_state(
            f"{player_id} disconnected. Waiting up to "
            f"{RECONNECT_TIMEOUT}s for reconnect..."
        )


def expire_reconnects():
    """
    Forfeit any player who did not reconnect in time.
    Called by the main thread about once a second.
    """

    with game_lock:

        now = time.monotonic()

        for player_id, deadline in list(
            reconnect_deadlines.items()
        ):

            if now < deadline:

                if now - grace_logged.get(player_id, 0) >= GRACE_LOG_INTERVAL:

                    grace_logged[player_id] = now

                    log(
                        f"[STATE] Waiting for {player_id} to reconnect: "
                        f"{int(deadline - now)}s left. "
                        f"Preserved: {describe_state()}"
                    )

                continue

            del reconnect_deadlines[player_id]

            log(
                f"[STATE] Grace period expired: {player_id} did not "
                "reconnect in time. Ending match."
            )

            opponent = other_player(
                player_id
            )

            if opponent in players:
                end_game(opponent, "FORFEIT")

            else:
                # Both players are gone.
                end_game(None, "ABANDONED")


# --------------------------------------------------
# MESSAGE DISPATCHER
# --------------------------------------------------

def process_message(player_id, sock, message):

    # Envelope check needs no shared state, so no lock.
    valid, error = validate_message(
        message
    )

    if not valid:

        # Lock only to keep this send from interleaving
        # with a broadcast on the same socket.
        with game_lock:

            send_error(
                sock,
                error,
                "Invalid protocol message."
            )

        return

    msg_type = message["msg_type"]

    if msg_type == "ACTION":

        with game_lock:

            handle_action(
                player_id,
                sock,
                message["payload"]
            )

    elif msg_type == "DISCONNECT":

        handle_disconnect(
            player_id,
            sock,
            forfeit=True
        )

    # A second CONNECT after joining is ignored.


# --------------------------------------------------
# CLIENT THREAD
# --------------------------------------------------

def handle_client(sock, address):

    log(
        "Connection from",
        address
    )

    # Assigned once this connection's CONNECT is accepted.
    player_id = None

    # Per-connection framing buffer: local to this thread.
    buffer = b""

    # Why this connection ended, for the disconnect log.
    reason = "EOF: peer closed the connection (TCP FIN)"

    try:

        while True:

            try:

                # Never hold game_lock while blocked in recv().
                messages, buffer, connected = (
                    receive_messages(
                        sock,
                        buffer
                    )
                )

            except TimeoutError as error:

                # settimeout() expired with no data. A joined
                # player is just waiting for their opponent; a
                # connection that never sent CONNECT is dropped.
                # A kernel ETIMEDOUT (dead peer) has an errno.
                if error.errno is None and player_id is not None:
                    continue

                raise

            # recv() returned b""
            if not connected:
                break

            for message in messages:

                if player_id is None:

                    player_id, rejected = process_join(
                        sock,
                        address,
                        message
                    )

                    if rejected:
                        return

                    continue

                process_message(
                    player_id,
                    sock,
                    message
                )

            # DISCONNECT (or a failed send) already removed
            # this socket.
            if (
                player_id is not None
                and players.get(player_id) is not sock
            ):
                break

    except ConnectionResetError as error:

        # Peer aborted (RST): killed client, Ctrl+C, network drop.
        reason = f"ConnectionResetError caught ({error})"

        log(
            f"[ERROR] ConnectionResetError from {player_id or address}: "
            f"{error}"
        )

    except BrokenPipeError as error:

        reason = f"BrokenPipeError caught ({error})"

        log(
            f"[ERROR] BrokenPipeError for {player_id or address}: {error}"
        )

    except OSError as error:

        # Abort, keepalive/kernel timeout, or the socket was
        # closed by another thread (seat reclaimed, shutdown).
        reason = f"{type(error).__name__} caught ({error})"

        if player_id is not None and players.get(player_id) is not sock:

            # Our socket was closed on purpose (seat taken over
            # by a reconnect, or shutdown). Nothing to report.
            pass

        else:

            log(
                "Connection error for",
                player_id or address,
                ":",
                error
            )

    finally:

        if player_id is None:

            try:
                sock.close()

            except OSError:
                pass

        else:

            handle_disconnect(
                player_id,
                sock,
                reason=reason
            )


# --------------------------------------------------
# JOINING AND RECONNECTING
# --------------------------------------------------

def process_join(sock, address, message):
    """
    Handle a message from a connection that has no seat yet.
    Returns (player_id, rejected). player_id is None until a
    CONNECT is accepted; rejected means the socket was closed.
    """

    valid, error = validate_message(
        message
    )

    name = None

    if valid and message["msg_type"] == "CONNECT":

        name = message["payload"].get(
            "name"
        )

        if isinstance(name, str):
            name = name.strip()[:32]

    with game_lock:

        if not valid:

            send_error(
                sock,
                error,
                "Invalid protocol message."
            )

            return None, False

        if message["msg_type"] != "CONNECT":

            send_error(
                sock,
                "NOT_JOINED",
                "Send CONNECT before anything else."
            )

            return None, False

        if not name:

            send_error(
                sock,
                "INVALID_NAME",
                "CONNECT needs a non-empty name."
            )

            return None, False

        player_id, rejected = _join_locked(
            sock,
            address,
            name
        )

    try_start_game()

    return player_id, rejected


def _reject_locked(sock, code, text):

    send_error(
        sock,
        code,
        text
    )

    try:
        sock.close()

    except OSError:
        pass

    return None, True


def _join_locked(sock, address, name):
    """
    Seat a new player in the lobby, or give a dropped player
    their seat back. A returning player is matched by name; the IP the
    player connects from.
    """

    identity = (
        name,
        address[0]
    )

    if game.state == "WAITING_FOR_PLAYERS":

        if len(players) >= 2:
            return _reject_locked(
                sock,
                "GAME_FULL",
                "Two players are already connected."
            )

        # Names must be unique so a returning player can be
        # matched to exactly one seat.
        if any(
            seated_name == name
            for seated_name, _ in identities.values()
        ):
            return _reject_locked(
                sock,
                "NAME_TAKEN",
                "That name is already taken."
            )

        if "Player_1" not in players:
            player_id = "Player_1"

        else:
            player_id = "Player_2"

        players[player_id] = sock
        identities[player_id] = identity

        log(
            player_id,
            "is",
            name,
            "from",
            address[0]
        )

        send_to(
            player_id,
            create_message(
                "LOBBY_WAIT",
                "SERVER",
                {
                    "players_connected": len(players),
                    "players_required": 2
                }
            )
        )

        # LOBBY_WAIT may have failed and removed the player.
        if players.get(player_id) is not sock:
            return None, True

        return player_id, False

    if game.state == "GAME_OVER":
        return _reject_locked(
            sock,
            "GAME_FULL",
            "The match is over."
        )

    # A returning player is recognized by their alias. The IP
    # is only logged: a CML client may get a new DHCP lease.
    for player_id, (seated_name, seated_ip) in list(identities.items()):

        if seated_name != name:
            continue

        if player_id in players:

            # The old connection is still open on our side,
            # e.g. the link died without FIN/RST and keepalive
            # has not noticed yet. The player is clearly back,
            # so the new socket takes over the seat.
            log(
                f"[RECONNECT] {player_id} ({name}) is back from "
                f"{address[0]} while the old connection from "
                f"{seated_ip} still looks open; replacing it."
            )

            old_sock = players.pop(player_id)

            try:
                # shutdown() wakes the old worker's blocked recv().
                old_sock.shutdown(socket.SHUT_RDWR)

            except OSError:
                pass

            try:
                old_sock.close()

            except OSError:
                pass

            reconnect_deadlines[player_id] = time.monotonic()

        identities[player_id] = identity

        _resume_locked(
            player_id,
            sock
        )

        return player_id, False

    if reconnect_deadlines:
        return _reject_locked(
            sock,
            "RECONNECT_REJECTED",
            "A match is paused. Only the player who left can "
            "rejoin, using the same name they joined with."
        )

    return _reject_locked(
        sock,
        "GAME_FULL",
        "Two players are already connected."
    )


def _resume_locked(player_id, sock):
    """
    Put a returning player back in their seat and bring
    their screen up to date.
    """

    global state_seq

    del reconnect_deadlines[player_id]
    grace_logged.pop(player_id, None)

    players[player_id] = sock

    log(
        f"[RECONNECT] {player_id} ({identities[player_id][0]}) "
        f"re-attached from {identities[player_id][1]}. "
        f"Restoring: {describe_state()}"
    )

    # One STATE_RESUME per connected player, each carrying that
    # player's private hand plus the shared state. Both share
    # one new seq number.
    state_seq += 1

    last_action = f"{player_id} reconnected"

    for seat in list(players):

        message = create_message(
            "STATE_RESUME",
            "SERVER",
            {
                "your_role": seat,
                "opponent": other_player(seat),
                "resumed_player": player_id,
                "max_rounds": game.max_rounds,
                "starting_chips": STARTING_CHIPS,
                "hand": game.get_hand(seat),
                "state": state_payload(last_action)
            }
        )

        send_to(
            seat,
            message
        )

    log(
        f"[RECONNECT] STATE_RESUME sent to {', '.join(players)}. "
        + ("Game resumed." if not reconnect_deadlines else
           "Still waiting for the other player.")
    )


def try_start_game():

    with game_lock:

        if (
            len(players) == 2
            and game.state == "WAITING_FOR_PLAYERS"
        ):

            start_game()


# --------------------------------------------------
# SHUTDOWN
# --------------------------------------------------

def shutdown():

    # Give clients a moment to read GAME_OVER and close
    # their end first, so no unread data triggers a reset.
    for thread in worker_threads:
        thread.join(
            SHUTDOWN_GRACE
        )

    with game_lock:

        for sock in players.values():

            try:
                sock.close()

            except OSError:
                pass

        players.clear()

    server_socket.close()

    log(
        "Server shut down."
    )


# --------------------------------------------------
# COMMAND LINE
# --------------------------------------------------

def parse_args():
    """
    Parse -p (required). argparse supplies -h and prints the
    usage line on a missing or invalid argument.
    """

    parser = argparse.ArgumentParser(
        description=(
            "Two-player five-card draw poker server. "
            f"Listens on {HOST} at the given TCP port."
        ),
        epilog="example: python3 server.py -p 8080"
    )

    parser.add_argument(
        "-p",
        "--port",
        type=port_number,
        required=True,
        help="TCP port to listen on (1024-65535)"
    )

    parser.add_argument(
        "-g",
        "--grace",
        type=int,
        default=RECONNECT_TIMEOUT,
        help=(
            "seconds a disconnected player has to reconnect "
            f"before forfeiting (default {RECONNECT_TIMEOUT})"
        )
    )

    args = parser.parse_args()

    if args.grace < 1:
        parser.error("grace period must be at least 1 second")

    return args


# --------------------------------------------------
# MAIN SERVER
# --------------------------------------------------

def main():

    global RECONNECT_TIMEOUT

    args = parse_args()
    port = args.port

    RECONNECT_TIMEOUT = args.grace

    try:
        server_socket.bind(
            (HOST, port)
        )

    except OSError as error:

        log(
            f"[ERROR] Cannot listen on port {port}: {error}"
        )

        log(
            "Is another server already running on that port?"
        )

        raise SystemExit(1)

    server_socket.listen(2)

    # Wake up regularly so the loop can notice game over.
    server_socket.settimeout(
        ACCEPT_TIMEOUT
    )

    log(
        f"Poker server listening on {HOST}:{port} "
        f"(reconnect grace period {RECONNECT_TIMEOUT}s)"
    )

    try:

        # Keep accepting for the whole match so a third
        # client is rejected with GAME_FULL instead of
        # hanging in the backlog.
        while not game_over_event.is_set():

            expire_reconnects()

            try:
                sock, address = (
                    server_socket.accept()
                )

            except TimeoutError:
                continue

            # The accepted socket must not inherit the
            # listening socket's short timeout.
            sock.settimeout(
                SOCKET_TIMEOUT
            )

            # TCP_NODELAY plus tuned keepalive (see protocol.py).
            tune_socket(
                sock
            )

            # The worker reads CONNECT and decides whether this
            # is a new player, a returning one, or a rejection.
            thread = threading.Thread(
                target=handle_client,
                args=(
                    sock,
                    address
                ),
                daemon=True
            )

            worker_threads.append(
                thread
            )

            thread.start()

    except KeyboardInterrupt:

        log(
            "\nServer interrupted."
        )

    finally:

        shutdown()


if __name__ == "__main__":
    main()
