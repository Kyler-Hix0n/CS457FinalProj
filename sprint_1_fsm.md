# CS457 Sprint 1 — Game State Machine (FSM) Specification

## 1. Scope

This document specifies the **target server-side finite state machine** for a two-player Five-Card Draw Poker match. The server controls transitions and rejects illegal moves. The current prototype does not yet enforce every betting/draw transition shown below; the diagram is the planned design for implementation.

## 2. State diagram

The following is native Mermaid `stateDiagram-v2` source intended to render directly on GitHub.

```mermaid
stateDiagram-v2
    [*] --> INIT
    INIT --> WAITING_FOR_PLAYERS: Bind/listen succeeds
    WAITING_FOR_PLAYERS --> WAITING_FOR_PLAYERS: First player joins / LOBBY_WAIT
    WAITING_FOR_PLAYERS --> GAME_START: Second player joins / assign roles
    GAME_START --> DEAL: Initialize match and first player
    DEAL --> BETTING_1: Shuffle, deal private HAND messages
    BETTING_1 --> EVALUATE_MOVE: Active player sends ACTION
    DRAW_PHASE --> EVALUATE_MOVE: Active player sends ACTION
    BETTING_2 --> EVALUATE_MOVE: Active player sends ACTION
    EVALUATE_MOVE --> PLAYER_TURN: Valid action / apply state change
    EVALUATE_MOVE --> ERROR_RESPONSE: Malformed, illegal, or out-of-turn action
    ERROR_RESPONSE --> BETTING_1: Return to first betting phase
    ERROR_RESPONSE --> DRAW_PHASE: Return to draw phase
    ERROR_RESPONSE --> BETTING_2: Return to second betting phase
    PLAYER_TURN --> BETTING_1: First betting phase continues
    PLAYER_TURN --> DRAW_PHASE: First betting phase closes
    PLAYER_TURN --> BETTING_2: Both players finish drawing
    PLAYER_TURN --> SHOWDOWN: Second betting phase closes
    PLAYER_TURN --> ROUND_OVER: Valid FOLD / opponent wins round
    SHOWDOWN --> ROUND_OVER: Compare poker hands / determine winner or tie
    ROUND_OVER --> CHECK_MATCH: Record scores and streaks
    CHECK_MATCH --> DEAL: Match continues / increment round
    CHECK_MATCH --> GAME_OVER: Three-win streak or round limit
    GAME_OVER --> CLEANUP: Broadcast result / close sockets
    CLEANUP --> [*]
    WAITING_FOR_PLAYERS --> CLEANUP: Server shutdown
    BETTING_1 --> FORFEIT: DISCONNECT (quit)
    DRAW_PHASE --> FORFEIT: DISCONNECT (quit)
    BETTING_2 --> FORFEIT: DISCONNECT (quit)
    BETTING_1 --> PAUSED: Connection dropped / STATE_UPDATE (paused) to opponent
    DRAW_PHASE --> PAUSED: Connection dropped / STATE_UPDATE (paused) to opponent
    BETTING_2 --> PAUSED: Connection dropped / STATE_UPDATE (paused) to opponent
    PAUSED --> BETTING_1: Same name reconnects / STATE_RESUME to both
    PAUSED --> DRAW_PHASE: Same name reconnects / STATE_RESUME to both
    PAUSED --> BETTING_2: Same name reconnects / STATE_RESUME to both
    PAUSED --> FORFEIT: 60 s grace period expires
    FORFEIT --> GAME_OVER: Award remaining player match win
```

**Implementation detail:** `PLAYER_TURN` and `EVALUATE_MOVE` are logical processing states. The concrete implementation may represent the current betting/draw phase as a separate variable; it must still enforce equivalent transition guards.

## 3. State responsibilities

| State | Server behavior | Exit trigger |
|---|---|---|
| `INIT` | Create socket, game object, synchronization primitives | Server begins listening |
| `WAITING_FOR_PLAYERS` | Accept up to two sockets, assign `Player_1` and `Player_2`, send `LOBBY_WAIT` | Two players connected |
| `GAME_START` | Initialize match, announce player roles, maximum rounds and first player | Initialization complete |
| `DEAL` | Create/shuffle deck, deal five unique cards to each player, send private `HAND` | Cards delivered |
| `BETTING_1` | Accept legal first-round betting actions from active player | Betting round closes or fold |
| `DRAW_PHASE` | Allow each player one draw of 0–5 indexed cards | Both players complete draw |
| `BETTING_2` | Accept legal final-round betting actions | Betting round closes or fold |
| `PLAYER_TURN` | Select next actor or next phase after valid move | Phase-dependent transition |
| `EVALUATE_MOVE` | Validate schema, socket identity, turn, phase, action-specific conditions | Valid move or `ERROR` |
| `ERROR_RESPONSE` | Send error to offending client; do not mutate game | Resume same phase |
| `SHOWDOWN` | Evaluate both hands and compare rank/tie-break tuples | Outcome determined |
| `ROUND_OVER` | Announce winner/tie and update wins/streaks | Round results recorded |
| `CHECK_MATCH` | Test three consecutive wins or 10-round limit | Continue or end |
| `PAUSED` | A seat is `TEMPORARILY_DISCONNECTED`; game object kept unchanged; `STATE_UPDATE` carries `paused: true`; every `ACTION` gets `ERROR GAME_PAUSED` | Same name reconnects (`STATE_RESUME`) or grace period expires |
| `FORFEIT` | Resolve confirmed player departure during active match | Award opponent victory |
| `GAME_OVER` | Announce match winner/draw and reason | Final message attempted |
| `CLEANUP` | Close sockets, remove players, release resources | Shutdown complete |

## 4. Action guards and transitions

### Common rules

- Only the socket assigned to `active_player` may submit an `ACTION`.
- `CHECK`, `BET`, `CALL`, `ALL_IN`, and `FOLD` are betting actions; `DRAW` is permitted only in `DRAW_PHASE`.
- `DRAW` may be performed at most once per player per round. Track `draw_completed` per player.
- Invalid JSON, invalid indexes, unknown actions, and out-of-turn actions generate `ERROR` and preserve the current phase, active player, hands, and scores.
- `FOLD` during a legal betting turn immediately awards the round to the opponent, then enters `ROUND_OVER`.

### Betting-round rules

- Each player starts the match with 100 chips. The server tracks each player's stack, their contribution in the current betting phase, their contribution for the round, and the pot.
- `CHECK` is valid only when no amount is owed. Two checks (with no intervening bet) close the betting phase.
- `BET(amount)` is valid only when no amount is owed. The amount must be a positive integer no larger than the smaller of the two stacks, so every bet can always be called. It moves chips into the pot and creates an outstanding amount to call or fold against.
- `CALL` is valid only when an outstanding bet exists. It moves the owed chips into the pot and closes the betting phase.
- `ALL_IN` puts in the player's whole stack, capped at what the opponent can match (chips above the cap could never be won, so they stay with the player). With no bet outstanding it acts as a bet. Facing a bet, it acts as a raise if it puts in more than the amount owed (the opponent must then `CALL` or `FOLD`), or as a call if it only matches the bet.
- `ALL_IN` is the only way to raise; `BET` cannot raise.
- Closing `BETTING_1` enters `DRAW_PHASE`. Closing `BETTING_2` enters `SHOWDOWN`.
- **Payout:** the round winner takes the whole pot. On a tied showdown, each player gets back what they put in. A fold gives the pot to the opponent.

### Draw rules

- A draw request includes distinct card positions 0–4; an empty list means keep all cards.
- The server draws replacements from the remaining shuffled deck and sends an updated `HAND` only to the requesting player.
- After both players have drawn once, transition to `BETTING_2`. If either player is all in (0 chips), skip `BETTING_2` and go straight to `SHOWDOWN`.

## 5. Match rules

- At `SHOWDOWN`, compare standard five-card poker hand rankings and kickers. Equal tuples yield a tied round.
- A round win increments that player's consecutive-win streak and resets the opponent's streak. A tie resets both streaks under the current design.
- **Out of chips:** a player whose stack reaches 0 after the payout loses the match (`OUT_OF_CHIPS`). This is checked before the streak rule.
- **Match victory:** first player to win three consecutive rounds.
- **Round limit:** after 10 rounds without a three-win streak, end the match as a draw.
- **Custom first-player rule:** initially each player has a 50% chance to act first. After a player wins a round, that player has a fixed 40% chance (the opponent 60%) of acting first next round. The penalty does not accumulate across wins, and a tied round resets the odds to 50/50. The round's first player acts first in every phase of that round.

## 6. Disconnects, errors, and lifecycle

- **Intentional quit:** `DISCONNECT` message followed by TCP close; during a match, transition to `FORFEIT` and then `GAME_OVER`.
- **Dropped connection:** `recv()` returns `b''`, or `ConnectionResetError`, `BrokenPipeError`, `ConnectionAbortedError`, or another `OSError` such as a keepalive timeout, without a `DISCONNECT` first. A client closed with Ctrl+C sends an RST (not `DISCONNECT`), so it lands here too. During a match the game is **paused, not ended**: the seat is marked `TEMPORARILY_DISCONNECTED`, every field (phase, active player, hands, deck, pot, chips, scores) is kept, and the server logs the preserved state. The opponent gets a `STATE_UPDATE` with `paused: true`, `player_status`, `reconnect_remaining`, and `last_action` "Player_X disconnected. Waiting up to 60s for reconnect...". Clients do not prompt while paused, and every `ACTION` is refused with `GAME_PAUSED`.
- **Reconnect:** a new connection whose `CONNECT` name matches the dropped player retakes that role. Only the name is compared; the IP is logged, since a CML client may get a new DHCP lease. The server sends `STATE_RESUME` to each connected player (one shared `seq`), carrying that player's own hand and the full public state. Play continues from the same phase and turn.
- **Half-open takeover:** if the name belongs to a seat that still looks connected (the old link died without FIN or RST), the server closes the old socket and hands the seat to the new connection, then sends `STATE_RESUME` the same way.
- **Reconnect timeout:** if the player isn't back within the grace period (60 s by default, set with the server's `-g`/`--grace` flag), transition to `FORFEIT` (or `GAME_OVER` with reason `ABANDONED` if both players are gone).
- **Before match starts:** remove disconnected waiting player; keep or reset lobby as appropriate.
- **After match ends:** reject or ignore gameplay actions, close sockets, and enter `CLEANUP`.
- **Concurrency:** validate and mutate state under a lock; make disconnect/forfeit processing idempotent to avoid duplicate results.

## 7. Transition examples

| Current state | Event | Result |
|---|---|---|
| `WAITING_FOR_PLAYERS` | Second player connects | `GAME_START` |
| `BETTING_1` | Active player checks; other player also checks | `DRAW_PHASE` |
| `BETTING_1` | Active player bets; opponent calls | `DRAW_PHASE` |
| `DRAW_PHASE` | First player's valid draw | Same phase, next player |
| `DRAW_PHASE` | Second player's valid draw | `BETTING_2` |
| `BETTING_2` | Betting closes | `SHOWDOWN` |
| Any active phase | Out-of-turn action | `ERROR`, unchanged state |
| Any active phase | Invalid draw index | `ERROR`, unchanged state |
| Any active phase | `DISCONNECT` (player chose `Q`) | `FORFEIT` → `GAME_OVER` |
| Any active phase | Connection dropped without `DISCONNECT` | `PAUSED`, `STATE_UPDATE` (`paused: true`) to opponent |
| `PAUSED` | Same name reconnects | Same phase and turn, `STATE_RESUME` to both |
| `PAUSED` | Grace period (60 s) expires | `FORFEIT` → `GAME_OVER` |
| `CHECK_MATCH` | Streak reaches 3 | `GAME_OVER` |
| `CHECK_MATCH` | Round 10 ends without streak | `GAME_OVER` as draw |

## 8. Implementation alignment

The existing code already models much of the game lifecycle, player turns, poker hands, round results, and disconnects. However, repeated-draw prevention, complete betting rules, and strict phase transitions are still outstanding. This file describes the **intended FSM**, not a claim that every transition currently passes an integration test.
