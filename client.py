"""
Terminal client for two-player five-card draw poker.

Usage:
    python3 client.py -i <server_hostname> -p <port> [-n NAME] [--ascii]

The hostname is resolved through DNS at startup; no server IP
address is hard-coded.

Threads:
  * The receive thread reads server messages and prints them
    as soon as they arrive (opponent disconnects, resumes, ...),
    even while the player is typing.
  * The main thread owns the keyboard. When it is this player's
    turn the receive thread queues a turn request; the main
    thread prompts for a move and sends it. A prompt is
    cancelled if the game state changes underneath it (for
    example the opponent drops and the game pauses).

Ctrl+C leaves WITHOUT forfeiting: the server keeps the seat for
its grace period, and running the client again with the same
name resumes the match (STATE_RESUME).
"""

import argparse
import os
import queue
import select
import socket
import struct
import sys
import threading

from protocol import (
    port_number,
    create_message,
    send_message,
    receive_messages,
    tune_socket,
    TEMPORARILY_DISCONNECTED
)


SPACER = "==================="


# ---------------------------------------------------
# CLIENT STATE
# ---------------------------------------------------

sock = socket.socket(
    socket.AF_INET,
    socket.SOCK_STREAM
)

player_id = None
running = True

# Most recent state payload (STATE_UPDATE or STATE_RESUME).
last_state = None

# Turn requests from the receive thread: (token, state).
turn_queue = queue.Queue()

# Every change that affects whether we should be prompting
# bumps the token. A queued request or an open prompt whose
# token is no longer current is stale and is dropped.
turn_token = 0
turn_lock = threading.Lock()

ascii_only = False


class PromptCancelled(Exception):
    """The prompt became stale (state changed or game ended)."""


def request_turn(state):
    """Receive thread: ask the main thread to prompt for a move."""

    global turn_token

    with turn_lock:
        turn_token += 1
        turn_queue.put((turn_token, state))


def cancel_turn():
    """Receive thread: invalidate any open or queued prompt."""

    global turn_token

    with turn_lock:
        turn_token += 1


def current_token():

    with turn_lock:
        return turn_token


# ---------------------------------------------------
# CARD DISPLAY
# ---------------------------------------------------

SUIT_SYMBOLS = {
    "H": "♥",
    "D": "♦",
    "C": "♣",
    "S": "♠"
}


def pretty_card(card):

    rank = card[:-1]
    suit = card[-1]

    if ascii_only:
        return rank + suit

    return rank + SUIT_SYMBOLS.get(suit, suit)


def display_hand(cards):

    print("\nYour hand:")

    for index, card in enumerate(cards):
        print(f"[{index}] {pretty_card(card)}")

    print()


def display_state(state):

    print("\n--- Game State ---")
    print("Round:", state["round"])
    print("Active player:", state["active_player"])
    print("Phase:", state["phase"])

    print(
        "Pot:", state.get("pot", 0),
        "| Bet to call:", state.get("current_bet", 0)
    )

    print(
        "Chips:",
        state.get("player_1_chips"), "-", state.get("player_2_chips")
    )

    print("Last action:", state.get("last_action"))

    print(
        "Score:",
        state["player_1_wins"], "-", state["player_2_wins"]
    )

    print(
        "Streaks:",
        state["player_1_streak"], "-", state["player_2_streak"]
    )

    status = state.get("player_status", {})
    remaining = state.get("reconnect_remaining", {})

    for seat in sorted(status):

        if status[seat] == TEMPORARILY_DISCONNECTED:

            seconds = remaining.get(seat)
            extra = f" ({seconds}s left to reconnect)" if seconds is not None else ""

            print(f"Status: {seat} is {TEMPORARILY_DISCONNECTED}{extra}")


def is_my_turn(state):

    return (
        state is not None
        and state.get("active_player") == player_id
        and not state.get("paused")
    )


# ---------------------------------------------------
# KEYBOARD INPUT (main thread only)
# ---------------------------------------------------

def read_line(prompt, token):
    """
    input() that gives up when the prompt goes stale or the
    game ends. On POSIX terminals stdin is polled with select()
    so the receive thread can cancel the prompt; elsewhere this
    falls back to a plain blocking input().
    """

    if os.name != "posix" or not sys.stdin.isatty():
        line = input(prompt)

        if token != current_token() or not running:
            raise PromptCancelled()

        return line

    print(prompt, end="", flush=True)

    while True:

        if not running or token != current_token():
            print()
            raise PromptCancelled()

        ready, _, _ = select.select([sys.stdin], [], [], 0.25)

        if ready:
            line = sys.stdin.readline()

            if line == "":
                raise EOFError()

            return line.rstrip("\n")


# ---------------------------------------------------
# SEND ACTION
# ---------------------------------------------------

def send_action(action, **kwargs):

    payload = {
        "action": action
    }

    payload.update(kwargs)

    send_message(
        sock,
        create_message("ACTION", player_id, payload)
    )


def send_quit():

    global running

    send_message(
        sock,
        create_message("DISCONNECT", player_id, {"reason": "QUIT"})
    )

    print("You left the game (forfeit).")

    running = False


# ---------------------------------------------------
# PLAYER TURN
# ---------------------------------------------------

def legal_choices(state):
    """
    Only offer actions the server will accept in this phase.
    The server still validates everything.
    """

    if state["phase"] == "DRAW_PHASE":
        return ["DRAW"]

    current_bet = state.get("current_bet", 0)
    all_in = state.get("all_in_amount", 0)

    if current_bet > 0:

        # When the opponent is already all in, ALL_IN would
        # only match the bet, which is the same as CALL.
        if all_in > current_bet:
            return ["CALL", "ALL_IN", "FOLD"]

        return ["CALL", "FOLD"]

    return ["CHECK", "BET", "ALL_IN", "FOLD"]


def choice_label(action, state):

    if action == "ALL_IN":
        return f"All in ({state.get('all_in_amount', 0)})"

    if action == "CALL":
        return f"Call ({state.get('current_bet', 0)})"

    return action.title()


def my_chips(state):

    if player_id == "Player_1":
        return state.get("player_1_chips")

    return state.get("player_2_chips")


def take_turn(state, token):
    """
    Prompt until one action has been sent (or the player quits).
    Raises PromptCancelled if the state changes meanwhile.
    """

    choices = legal_choices(state)

    print("\n>>> YOUR TURN <<<")
    print("Your chips:", my_chips(state))

    if state.get("current_bet", 0) > 0:
        print("Bet to call:", state["current_bet"])

    while True:

        for number, action in enumerate(choices, start=1):
            print(f"{number}. {choice_label(action, state)}")

        print("Q. Quit (forfeits the match)")

        choice = read_line("> ", token).strip().lower()

        if choice == "q":
            send_quit()
            return

        if not choice.isdigit() or not 1 <= int(choice) <= len(choices):
            print("Invalid selection.")
            continue

        action = choices[int(choice) - 1]

        if action == "BET":

            max_bet = state.get("max_bet", 0)

            try:
                amount = int(read_line(f"Bet amount (1-{max_bet}): ", token))

            except ValueError:
                print("Bet must be a number.")
                continue

            if not 1 <= amount <= max_bet:
                print(f"Bet must be between 1 and {max_bet}.")
                continue

            send_action("BET", amount=amount)

        elif action == "DRAW":

            raw = read_line(
                "Card positions to replace "
                "(example: 0,2,4 or blank to keep all): ",
                token
            )

            try:
                indexes = [
                    int(value.strip())
                    for value in raw.split(",")
                    if value.strip()
                ]

            except ValueError:
                print("Invalid card indexes.")
                continue

            send_action("DRAW", cards=indexes)

        else:
            # CHECK, CALL, ALL_IN, FOLD
            send_action(action)

        print("Move sent. Waiting for server...")
        return


# ---------------------------------------------------
# HANDLE SERVER MESSAGES (receive thread)
# ---------------------------------------------------

def apply_state(state):
    """Show a new state and prompt or stand down accordingly."""

    global last_state

    display_state(state)

    seq = state.get("seq")

    if (
        last_state is not None
        and seq is not None
        and last_state.get("seq") is not None
        and seq != last_state["seq"] + 1
    ):
        print("Warning: missed a state update.")

    last_state = state

    if is_my_turn(state):
        request_turn(state)

    else:
        cancel_turn()

        if state.get("paused"):
            print("\nGame paused: waiting for a player to reconnect...")

        else:
            print("\nWaiting for opponent to act...")


def handle_message(message):

    global player_id
    global running
    global last_state

    msg_type = message.get("msg_type")
    payload = message.get("payload", {})

    if msg_type == "LOBBY_WAIT":

        print(
            "\nPlayers connected:",
            f"{payload['players_connected']}/{payload['players_required']}"
        )

        print("Waiting for opponent...")

    elif msg_type == "GAME_START":

        player_id = payload["your_role"]

        print("\n" + SPACER)
        print("GAME START")
        print(SPACER)
        print("You are:", player_id)
        print("First player:", payload["first_player"])
        print("Maximum rounds:", payload["max_rounds"])
        print("Starting chips:", payload.get("starting_chips"))

    elif msg_type == "HAND":

        display_hand(payload["cards"])

    elif msg_type == "STATE_UPDATE":

        apply_state(payload)

    elif msg_type == "STATE_RESUME":

        player_id = payload["your_role"]

        print("\n" + SPACER)
        print("STATE_RESUME")
        print(SPACER)

        if payload["resumed_player"] == player_id:
            print("Reconnected. Your seat, cards, chips and score were kept.")

        else:
            print(f"{payload['resumed_player']} reconnected. Resuming match.")

        print("You are:", player_id)

        display_hand(payload["hand"])

        # A resume is a fresh baseline: no seq-gap warning.
        last_state = None

        apply_state(payload["state"])

    elif msg_type == "ROUND_OVER":

        cancel_turn()

        print("\n" + SPACER)
        print("ROUND OVER")
        print(SPACER)

        if payload["winner"] is None:
            print("Round ended in a tie.")

        else:
            print("Winner:", payload["winner"])

        print("Reason:", payload["reason"])

        if payload.get("winning_hand"):
            print("Winning hand:", payload["winning_hand"])

        print("Pot:", payload.get("pot", 0))

        print(
            "Chips:",
            payload.get("player_1_chips"), "-", payload.get("player_2_chips")
        )

        print(
            "Score:",
            payload["player_1_wins"], "-", payload["player_2_wins"]
        )

        print(
            "Streaks:",
            payload["player_1_streak"], "-", payload["player_2_streak"]
        )

    elif msg_type == "ERROR":

        print("\nERROR:", payload.get("code"))
        print(payload.get("message"))

        # The opponent dropped. A STATE_RESUME will bring the
        # turn back when they return.
        if payload.get("code") == "GAME_PAUSED":
            cancel_turn()
            print("Waiting for your opponent to reconnect...")
            return

        # A rejected move changes nothing on the server, so no
        # new STATE_UPDATE is coming. Ask again.
        if is_my_turn(last_state) and running:
            request_turn(last_state)

    elif msg_type == "GAME_OVER":

        cancel_turn()

        print("\n" + SPACER)
        print("GAME OVER")
        print(SPACER)

        if payload["winner"] is None:
            print("The match is a draw.")

        elif payload["winner"] == player_id:
            print("You won the match.")

        else:
            print("You lost the match.")

        print("Winner:", payload["winner"])
        print("Reason:", payload["reason"])
        print("Rounds played:", payload["rounds_played"])

        print(
            "Final score:",
            payload["player_1_wins"], "-", payload["player_2_wins"]
        )

        print(
            "Final chips:",
            payload.get("player_1_chips"), "-", payload.get("player_2_chips")
        )

        running = False


# ---------------------------------------------------
# RECEIVE THREAD
# ---------------------------------------------------

def receive_loop():

    global running

    buffer = b""

    try:

        while running:

            messages, buffer, connected = receive_messages(sock, buffer)

            if not connected:

                if running:
                    print("\nServer closed the connection.")

                break

            for message in messages:
                handle_message(message)

    except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError) as error:

        if running:
            print(f"\nConnection to server lost ({type(error).__name__}).")

    except OSError:
        # Socket closed by the main thread on exit.
        pass

    running = False
    cancel_turn()


# ---------------------------------------------------
# COMMAND LINE AND DNS
# ---------------------------------------------------

def parse_args():
    """
    Parse -i and -p (both required) plus optional -n/--ascii.
    argparse supplies -h and prints the usage line on a missing
    or invalid argument.
    """

    parser = argparse.ArgumentParser(
        description="Five-card draw poker client.",
        epilog=(
            "examples:\n"
            "  python3 client.py -i localhost -p 8080\n"
            "  python3 client.py -i server.hixon.edu -p 8080 -n Kyler\n"
            "\n"
            "To reconnect after a drop, run the same command again\n"
            "with the same name within the server's grace period."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter
    )

    parser.add_argument(
        "-i", "--hostname",
        required=True,
        help="server DNS hostname (or IP address)"
    )

    parser.add_argument(
        "-p", "--port",
        type=port_number,
        required=True,
        help="server TCP port (1024-65535)"
    )

    parser.add_argument(
        "-n", "--name",
        help="player alias; reuse it to reconnect (prompted if omitted)"
    )

    parser.add_argument(
        "--ascii",
        action="store_true",
        help="show suits as letters (H D C S) for consoles without Unicode"
    )

    return parser.parse_args()


def resolve_server(hostname):
    """
    Resolve the server hostname to an IPv4 address via DNS.

    Exits with status 1 and a readable message, never a
    traceback, if the name does not resolve or the DNS server
    cannot be reached.
    """

    try:
        return socket.gethostbyname(hostname)

    except socket.gaierror as error:
        print(
            f"[ERROR] Unable to resolve DNS hostname '{hostname}' "
            f"({error.strerror})."
        )

    except UnicodeError:
        # Raised for names that cannot be IDNA-encoded,
        # e.g. a label longer than 63 characters.
        print(f"[ERROR] '{hostname}' is not a valid DNS hostname.")

    print(
        "Please check your Cisco router DNS configuration "
        "('ip dns server' / 'ip host') or verify domain spelling."
    )

    sys.exit(1)


def abort_connection():
    """
    Close the socket with an RST instead of a FIN (SO_LINGER
    with a zero timeout). This is what an abrupt drop looks
    like to the server: its recv() raises ConnectionResetError
    and it keeps the seat for the reconnect grace period.
    """

    try:
        sock.setsockopt(
            socket.SOL_SOCKET,
            socket.SO_LINGER,
            struct.pack("ii", 1, 0)
        )

    except OSError:
        pass

    try:
        sock.close()

    except OSError:
        pass


# ---------------------------------------------------
# MAIN CLIENT
# ---------------------------------------------------

def main():

    global running
    global ascii_only

    args = parse_args()

    ascii_only = args.ascii

    # Resolve before prompting so a bad hostname fails fast.
    server_ip = resolve_server(args.hostname)
    port = args.port

    print(SPACER)
    print("5-CARD DRAW POKER")
    print(SPACER)

    # Ask before connecting so the server is not left waiting
    # for CONNECT while the player types.
    name = args.name

    if name is None:
        try:
            name = input("Enter your name: ")

        except (KeyboardInterrupt, EOFError):
            print()
            sys.exit(0)

    name = name.strip() or "Player"

    try:
        sock.connect((server_ip, port))

    except ConnectionRefusedError:
        print(
            f"[ERROR] Could not connect to {args.hostname} "
            f"({server_ip}) on port {port}. Is the server running?"
        )
        sys.exit(1)

    except OSError as error:
        print("[ERROR] Connection error:", error)
        sys.exit(1)

    tune_socket(sock)

    print(f"Connected to {args.hostname} ({server_ip}:{port}) as '{name}'")

    send_message(
        sock,
        create_message("CONNECT", "UNASSIGNED", {"name": name})
    )

    receive_thread = threading.Thread(target=receive_loop, daemon=True)
    receive_thread.start()

    clean_exit = True

    try:

        while running:

            try:
                token, state = turn_queue.get(timeout=0.25)

            except queue.Empty:
                continue

            # A newer request or a pause superseded this one.
            if token != current_token():
                continue

            try:
                take_turn(state, token)

            except PromptCancelled:
                if running:
                    print("(Game state changed; prompt cancelled.)")

            except OSError as error:
                print(f"\nCould not send move: {error}")
                running = False

    except (KeyboardInterrupt, EOFError):

        clean_exit = False

        print(
            "\nConnection aborted. The server keeps your seat for its "
            f"grace period. Rejoin with: python3 client.py -i "
            f"{args.hostname} -p {port} -n {name}"
        )

    running = False

    if clean_exit:
        try:
            sock.close()

        except OSError:
            pass

    else:
        abort_connection()

    print("Disconnected.")


if __name__ == "__main__":
    main()
