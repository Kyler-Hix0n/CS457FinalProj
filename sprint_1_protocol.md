# CS457 Sprint 1 — Application Protocol Blueprint

## 1. Purpose and architecture

This specification defines the application-layer protocol for a two-player, terminal-based Five-Card Draw Poker game. A Python TCP server is authoritative for player assignment, deck order, hands, legal actions, rounds, scores, streaks, and match outcome. Two clients send requests and render server responses. This is the **target protocol design**; not every gameplay rule below is implemented in the current prototype.

## 2. Transport, encoding, and framing

- **Transport:** TCP over IPv4 (`AF_INET`, `SOCK_STREAM`). The server port is set with `-p`; examples use **8080** (any port 1024–65535 works, e.g. 5050). CML clients must use the server's configured address and the same port.
- **Socket options:** both sides call `protocol.tune_socket()` right after connecting/accepting. It turns on `TCP_NODELAY` (small interactive messages are not held back by Nagle's algorithm) and `SO_KEEPALIVE` with idle 10 s, probe interval 5 s, and 3 probes, so a peer that vanished without FIN or RST is detected in about 25 s.
- **Serialization:** one compact JSON object per message, encoded as UTF-8.
- **Frame boundary:** one LF byte (`0x0A`, written `\n`) after each serialized JSON object. Embedded newlines in JSON strings are escaped by the JSON serializer. A message is not complete until LF is received.
- **Send:** `sock.sendall((json.dumps(message, separators=(',', ':')) + '\n').encode('utf-8'))`.
- **Receive:** maintain a **per-connection byte buffer**, append each `recv()` chunk, extract each LF-terminated frame in a loop, decode UTF-8 and parse JSON only after a complete frame has been extracted. Keep any trailing incomplete bytes for the next `recv()` call.
- **Resource limits (planned hardening):** reject oversized frames (e.g., >64 KiB) and unreasonable nesting/payloads; do not allow unbounded buffer growth.

### Raw wire examples

Two back-to-back messages in one continuous TCP byte stream (the displayed `\n` represents an actual LF byte):

```text
{"msg_type":"CONNECT","player_id":"UNASSIGNED","payload":{"name":"Alex"},"timestamp":1727000000}\n{"msg_type":"ACTION","player_id":"Player_1","payload":{"action":"CHECK"},"timestamp":1727000005}\n
```

**Fragmentation:** `recv()` #1 may contain `{"msg_type":"CON`; `recv()` #2 may contain the remainder through `\n`. The parser retains #1 until #2 arrives. **Coalescing:** one `recv()` may contain both complete lines; the parser extracts and validates two messages. TCP packet boundaries never define message boundaries.

## 3. Envelope schema

Every message is a JSON object with these required fields:

| Field | Type | Meaning |
|---|---|---|
| `msg_type` | string | Protocol message discriminator (uppercase) |
| `player_id` | string | `Player_1`, `Player_2`, `SERVER`, or `UNASSIGNED` during initial join |
| `payload` | object | Message-specific fields; `{}` when empty |
| `timestamp` | integer | Unix epoch seconds assigned by sender |

**Trust boundary:** The server identifies the player from the accepted socket, not from a client-supplied `player_id`. The timestamp is diagnostic, not an authorization or ordering mechanism. TCP provides ordered bytes within each connection; the server determines authoritative action order.

## 4. Message catalog and exact payload contracts

All examples show complete envelopes. The exact payloads below are the **intended contract** and should be reconciled with the final implementation before the final-project submission.

### `CONNECT` — Client → Server

Purpose: request to join; server assigns the socket a role. Payload: `name` (nonempty string, display alias).

```json
{"msg_type":"CONNECT","player_id":"UNASSIGNED","payload":{"name":"Alex"},"timestamp":1727000000}
```

### `LOBBY_WAIT` — Server → Client

Purpose: report waiting-room status. Payload: `players_connected` (integer 0–2), `players_required` (integer, 2).

```json
{"msg_type":"LOBBY_WAIT","player_id":"SERVER","payload":{"players_connected":1,"players_required":2},"timestamp":1727000001}
```

### `GAME_START` — Server → Each client

Purpose: assign role and announce match configuration. Payload: `your_role` (string), `opponent` (string), `first_player` (string), `max_rounds` (integer), `round` (integer), `starting_chips` (integer, 100). A reconnect is announced with `STATE_RESUME`, not a second `GAME_START`.

```json
{"msg_type":"GAME_START","player_id":"SERVER","payload":{"your_role":"Player_1","opponent":"Player_2","round":1,"max_rounds":10,"first_player":"Player_1","starting_chips":100},"timestamp":1727000002}
```

### `HAND` — Server → One client only

Purpose: privately deliver the recipient's cards. Payload: `cards` (array of five unique card strings such as `AH`, `10D`), `round` (integer). **Never broadcast both hands.**

```json
{"msg_type":"HAND","player_id":"SERVER","payload":{"cards":["AH","10D","3S","KC","7H"],"round":1},"timestamp":1727000003}
```

### `ACTION` — Client → Server

Purpose: request a game move. Payload: `action` (one of `CHECK`, `BET`, `CALL`, `FOLD`, `DRAW`, `ALL_IN`); for `BET`, `amount` (positive integer, at most the smaller of the two players' chip stacks); `ALL_IN` takes no extra fields and puts in the player's whole stack, capped at what the opponent can match; for `DRAW`, `cards` (array of distinct integer indices 0–4, including empty array if standing pat is allowed).

```json
{"msg_type":"ACTION","player_id":"Player_1","payload":{"action":"DRAW","cards":[1,3]},"timestamp":1727000005}
```

```json
{"msg_type":"ACTION","player_id":"Player_1","payload":{"action":"BET","amount":10},"timestamp":1727000006}
```

### `STATE_UPDATE` — Server → Both clients

Purpose: publish public state after a legal action or transition. Payload: `round` (integer), `phase` (string), `active_player` (string or null), `last_action` (string), `wins` (object mapping player IDs to integers), `streaks` (same structure). No private cards.

Chip fields (both players start with 100 chips): `pot` (integer), `player_1_chips` and `player_2_chips` (chips not yet in the pot), and, for the active player during a betting phase, `current_bet` (chips needed to call), `max_bet` (largest legal `BET`), and `all_in_amount` (chips an `ALL_IN` would put in). These three are 0 outside betting phases.

Connection fields, present in every `STATE_UPDATE`: `seq` (integer, incremented for each state message), `paused` (boolean, `true` while either seat is `TEMPORARILY_DISCONNECTED`), `player_status` (object mapping `Player_1` and `Player_2` to `CONNECTED` or `TEMPORARILY_DISCONNECTED`), and `reconnect_remaining` (object mapping each disconnected role to the seconds left in its grace period; `{}` when nobody is missing). Clients do not prompt for a move while `paused` is `true`.

```json
{"msg_type":"STATE_UPDATE","player_id":"SERVER","payload":{"round":1,"phase":"DRAW_PHASE","active_player":"Player_2","last_action":"Player_1 DRAW","player_1_wins":0,"player_2_wins":0,"player_1_streak":0,"player_2_streak":0},"timestamp":1727000007}
```

When a player drops mid-match, the remaining player gets a `STATE_UPDATE` with `paused: true` instead of a separate notice. This example uses the exact field names the server sends:

```json
{"msg_type":"STATE_UPDATE","player_id":"SERVER","payload":{"round":2,"active_player":"Player_1","first_player":"Player_1","phase":"BETTING_1","current_bet":0,"max_bet":90,"all_in_amount":90,"pot":0,"player_1_chips":110,"player_2_chips":90,"player_1_wins":1,"player_2_wins":0,"player_1_streak":1,"player_2_streak":0,"last_action":"Player_2 disconnected. Waiting up to 60s for reconnect...","seq":6,"paused":true,"player_status":{"Player_1":"CONNECTED","Player_2":"TEMPORARILY_DISCONNECTED"},"reconnect_remaining":{"Player_2":59}},"timestamp":1727000020}
```

### `STATE_RESUME` — Server → Each connected client

Purpose: bring both screens back in sync after a dropped player reconnects. The server sends one `STATE_RESUME` to **each** connected player; both copies carry the same new `seq`. Payload: `your_role` (string), `opponent` (string), `resumed_player` (role that reconnected), `max_rounds` (integer), `starting_chips` (integer, 100), `hand` (array of the **recipient's** five cards only), and `state` (the full public state, same fields as `STATE_UPDATE`). Clients treat it as a fresh baseline for the `seq` check.

```json
{"msg_type":"STATE_RESUME","player_id":"SERVER","payload":{"your_role":"Player_2","opponent":"Player_1","resumed_player":"Player_2","max_rounds":10,"starting_chips":100,"hand":["QS","QD","9C","4H","2S"],"state":{"round":2,"active_player":"Player_1","first_player":"Player_1","phase":"BETTING_1","current_bet":0,"max_bet":90,"all_in_amount":90,"pot":0,"player_1_chips":110,"player_2_chips":90,"player_1_wins":1,"player_2_wins":0,"player_1_streak":1,"player_2_streak":0,"last_action":"Player_2 reconnected","seq":7,"paused":false,"player_status":{"Player_1":"CONNECTED","Player_2":"CONNECTED"},"reconnect_remaining":{}}},"timestamp":1727000040}
```

### `ROUND_OVER` — Server → Both clients

Purpose: publish round outcome. Payload: `round` (integer), `winner` (player ID or null for tie), `reason` (e.g. `SHOWDOWN`, `FOLD`, `TIE`), `winning_hand` (string such as `Two Pair`, or null if not a showdown), `player_1_wins`/`player_2_wins` and `player_1_streak`/`player_2_streak` (integers), `pot` (chips paid to the winner; split back on a tie), and `player_1_chips`/`player_2_chips` after the payout.

```json
{"msg_type":"ROUND_OVER","player_id":"SERVER","payload":{"round":1,"winner":"Player_1","reason":"SHOWDOWN","winning_hand":"Two Pair","player_1_wins":1,"player_2_wins":0,"player_1_streak":1,"player_2_streak":0},"timestamp":1727000010}
```

### `ERROR` — Server → One client

Purpose: reject malformed, unauthorized, or illegal requests without changing game state. Payload: `code` (string), `message` (string). Suggested codes: `MALFORMED_JSON`, `INVALID_MESSAGE`, `INVALID_ACTION`, `INVALID_BET`, `INVALID_CARD_INDEX`, `OUT_OF_TURN`, `INVALID_STATE`, `GAME_FULL`, plus these join and reconnect codes: `NOT_JOINED` (sent something other than `CONNECT` first), `INVALID_NAME` (empty name), `NAME_TAKEN` (name already used in the lobby; connection closed), `RECONNECT_REJECTED` (a match is paused but the name doesn't match either seated player; connection closed), and `GAME_PAUSED` (an `ACTION` arrived while the opponent is disconnected).

```json
{"msg_type":"ERROR","player_id":"SERVER","payload":{"code":"OUT_OF_TURN","message":"Wait for your turn"},"timestamp":1727000008}
```

### `DISCONNECT` — Client → Server

Purpose: intentional departure before socket closure. Payload: `reason` (string such as `QUIT`). The server treats a `DISCONNECT` during an active match as a forfeit. A connection that closes **without** `DISCONNECT` is treated as a drop, and the match is held for the player to reconnect (see `STATE_UPDATE` with `paused: true` and `STATE_RESUME`). The client sends `DISCONNECT` only when the player chooses `Q`; Ctrl+C closes the socket without it (Section 6), so it is not a forfeit.

```json
{"msg_type":"DISCONNECT","player_id":"Player_2","payload":{"reason":"QUIT"},"timestamp":1727000011}
```

### `GAME_OVER` — Server → Both clients when reachable

Purpose: publish match result. Payload: `winner` (player ID or null), `reason` (`OUT_OF_CHIPS`, `THREE_CONSECUTIVE_WINS`, `ROUND_LIMIT_DRAW`, `FORFEIT`, `ABANDONED`), `rounds_played` (integer), `player_1_wins`/`player_2_wins` (integers), and final `player_1_chips`/`player_2_chips`.

```json
{"msg_type":"GAME_OVER","player_id":"SERVER","payload":{"winner":"Player_1","reason":"FORFEIT","rounds_played":2,"player_1_wins":1,"player_2_wins":1,"player_1_chips":120,"player_2_chips":80},"timestamp":1727000012}
```

## 5. Validation and authoritative handling

1. Reject non-JSON data, non-object JSON, missing envelope fields, incorrect types, unknown message types, and unexpected client-to-server message types.
2. Bind the request to the **socket's assigned player role**, never blindly trust the claimed `player_id`.
3. For `ACTION`, validate required fields and values. `BET.amount` must be a positive integer (not a Boolean) no larger than either player's chip stack; `DRAW.cards` must be a list of unique integer indices 0–4.
4. Check game state, phase, turn ownership, and whether an action is currently legal **before mutating game state**. Invalid and out-of-turn actions produce `ERROR` and leave state unchanged.
5. Lock shared server state while validating and applying moves. Send private hands only to their owners; broadcast only public state.

## 6. Connection lifecycle and failure paths

**Joining:** the server assigns a role when it receives `CONNECT`, not at `accept()`. A player's identity is the `CONNECT` name (alias) only. The source IP is logged but not compared, because a CML client may get a new DHCP lease before it reconnects. Names must be unique in the lobby.

**Graceful departure:** Client sends `DISCONNECT`, then closes its socket. TCP normally performs FIN-based teardown. Server removes that player, closes resources, and awards a forfeit to the opponent if a match is underway.

**Dropped connection and reconnect:** if a player's connection closes mid-match without `DISCONNECT` (EOF, `ConnectionResetError`, `BrokenPipeError`, or another `OSError` such as a keepalive timeout), the server marks that seat `TEMPORARILY_DISCONNECTED`, leaves the game object untouched, and logs the preserved state. It then sends the remaining player a `STATE_UPDATE` with `paused: true`, the `player_status` and `reconnect_remaining` fields, and `last_action` `"Player_X disconnected. Waiting up to 60s for reconnect..."`. While paused, clients do not prompt and any `ACTION` gets `ERROR GAME_PAUSED`. A new connection whose `CONNECT` name matches the missing player gets that seat back; the server then sends `STATE_RESUME` to both connected players and play continues where it stopped. Any other connection is rejected with `RECONNECT_REJECTED`. The grace period is 60 s by default (server flag `-g`/`--grace`). If it runs out, the missing player forfeits (or the match ends as `ABANDONED` if both players are gone).

**Half-open takeover:** if a `CONNECT` arrives mid-match with the name of a seat that still looks connected (for example a link died without FIN or RST and keepalive has not noticed yet), the server shuts down and closes the old socket, gives the seat to the new connection, and sends `STATE_RESUME` to both players. The old worker's cleanup is then ignored, because its socket is no longer the one in the seat.

**Client exit paths:** choosing `Q` sends `DISCONNECT` (forfeit). Ctrl+C closes the socket with `SO_LINGER` 0, which sends an RST instead of a FIN; the server sees `ConnectionResetError` and holds the seat. Running the client again with the same `-n` name within the grace period resumes the match.

**EOF:** A zero-length result from `recv()` (`b''`) indicates that the peer's sending direction has closed. The receive loop must `break` and run cleanup; it must not repeatedly call `recv()` in a busy loop.

**Abrupt termination:** Handle `ConnectionResetError`, `BrokenPipeError`, `ConnectionAbortedError`, and applicable timeouts. A network outage may not immediately generate a TCP RST; configured timeouts or keepalives are needed for bounded failure detection (the tuned keepalive in Section 2 detects this in about 25 s). Once disconnection is confirmed, hold the seat for reconnection (as above) rather than crashing the whole server.

**Cleanup:** Avoid double-awarding a forfeit if EOF and a send failure race. Remove the socket from the player map, close it once, and prevent actions after `GAME_OVER`.

## 7. Design/implementation alignment notes

The existing prototype includes TCP, JSON, newline framing, player roles, private hands, and basic action handling. The **planned** phase-aware betting rules, repeated-draw prevention, full bet/call semantics, and first-player probability adjustment must be implemented or explicitly revised in the final specification. Do not claim they are complete merely because they appear here.
