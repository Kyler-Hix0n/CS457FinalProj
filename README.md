# CS457FinalProj: Two-Player Five-Card Draw Poker

A terminal poker game for two players. One Python TCP server runs the game and decides every result. Two clients connect to it, show each player their cards and the game state, and send the player's moves. The project runs on one computer, or in the CML lab topology (one router, three subnets) where clients find the server by its DNS name `server.hixon.edu`.

If a client drops mid-match (Ctrl+C, closed terminal, network failure), the server keeps the game in memory, marks the player `TEMPORARILY_DISCONNECTED`, and holds the seat for a 60-second grace period. Running the client again with the same name resumes the match with the same cards, chips, scores, and turn (`STATE_RESUME`).

## Requirements

- **Python 3.10 or newer.** Check with `python3 --version`.
- Standard library only, so there is nothing to `pip install`.
- Three terminals: one for the server and one for each player.

## Repository layout

| File | Purpose |
|---|---|
| `server.py` | Authoritative game server. Thread per client, one `game_lock`, and disconnect/reconnect handling. |
| `client.py` | Terminal client, one per player. A receive thread plus a keyboard (main) thread. |
| `game.py` | Deck, hand evaluation, betting and draw phases, scoring, match rules |
| `protocol.py` | LF-terminated JSON framing, message validation, shared socket options |
| `README.md` | This file |
| `sprint_0_sow.md` | Statement of Work (Sprint 0) |
| `sprint_1_protocol.md` | Application protocol blueprint: every message and payload |
| `sprint_1_fsm.md` | Finite state machine for the match, including the disconnect/pause states |
| `sprint_2_concurrency.md` | Server concurrency architecture: threads, locks, race analysis |
| `sprint_4_topology.yaml` | Exported CML topology (R1, Client1, Client2, Server, external connector) |
| `sprint_4_network_report.md` / `.pdf` | Sprint 4 network verification report |
| `sprint_4_dns_lookup.pcap` | Sprint 4 DNS capture |
| `sprint_5_report.md` | Sprint 5 report: impairment and reconnect testing, architecture, retrospective |
| `sprint_5_degraded_network.pcap` | Sprint 5 capture of gameplay under CML link impairment (full 5-round match) |
| `sprint_5_disconnect_reconnect.pcap` | Sprint 5 capture of a client drop (RST) and reconnect with `STATE_RESUME` under impairment |
| `docs/` | Sprint 3 execution log, Sprint 4 screenshots, Sprint 5 screenshots, AI prompt log |

## Running locally (one computer)

Run each command from the project folder (the one that contains `server.py`).

```bash
# Terminal 1: server
python3 server.py -p 8080

# Terminal 2: player 1
python3 client.py -i localhost -p 8080 -n Alice

# Terminal 3: player 2
python3 client.py -i localhost -p 8080 -n Bob
```

The server prints `Poker server listening on 0.0.0.0:8080 (reconnect grace period 60s)`. The first client shows `Players connected: 1/2`. When the second joins, both show `GAME START`, their own five cards, and the game state. If you leave out `-n`, the client asks for a name.

## Running in CML

Topology (see `sprint_4_topology.yaml`):

| Node | Interface | Address | Role |
|---|---|---|---|
| kh-R1 | Gi0/1 | 192.168.10.1 | Gateway, DHCP and DNS for Subnet A |
| kh-R1 | Gi0/2 | 192.168.11.1 | Gateway, DHCP and DNS for Subnet B |
| kh-R1 | Gi0/3 | 192.168.20.1 | Gateway for Subnet C |
| kh-Client1 | eth0 | 192.168.10.x (DHCP) | Player 1 |
| kh-Client2 | eth0 | 192.168.11.x (DHCP) | Player 2 |
| kh-Server | eth0 | 192.168.20.100 (static) | Game server; R1 resolves `server.hixon.edu` to this address |

**1. Install Python and get the code** on each Alpine node (`cisco`/`cisco`). This needs internet through R1's NAT:

```sh
sudo apk update
sudo apk add python3 git
git clone https://github.com/Kyler-Hix0n/CS457FinalProj.git
cd CS457FinalProj
```

**2. Start the server** on kh-Server:

```sh
python3 server.py -p 8080
```

**3. Start each client** on kh-Client1 and kh-Client2, using the DNS name and not an IP:

```sh
python3 client.py -i server.hixon.edu -p 8080 -n Kyler --ascii
```

`--ascii` prints suits as `H D C S`, in case the CML web console can't draw `♥ ♦ ♣ ♠`. The client resolves the hostname with `socket.gethostbyname()`. If DNS fails, it prints an `[ERROR]` pointing at the router DNS configuration and exits with status 1.

## Command-line options

| Program | Option | Meaning |
|---|---|---|
| `server.py` | `-h` | Show help and exit |
| `server.py` | `-p PORT` | **Required.** Port to listen on (1024-65535) |
| `server.py` | `-g SECONDS` | Reconnect grace period (default 60) |
| `client.py` | `-h` | Show help and exit |
| `client.py` | `-i HOSTNAME` | **Required.** Server DNS hostname or IP address |
| `client.py` | `-p PORT` | **Required.** Server port (1024-65535) |
| `client.py` | `-n NAME` | Player alias. Use the same one to reconnect. Prompted for if left out. |
| `client.py` | `--ascii` | Show suits as letters |

A missing or invalid option prints the usage line and an error, then exits with status 2.

## How to play

Each round goes through these phases. The round's first player acts first in every phase.

| Phase | Your options |
|---|---|
| `BETTING_1` | **Check**, **Bet**, **All in**, or **Fold** if no bet is outstanding. **Call**, **All in**, or **Fold** if your opponent has bet. |
| `DRAW_PHASE` | **Draw**: enter the card positions to replace, e.g. `0,2,4`. Leave it blank to keep all five. Each player draws once. |
| `BETTING_2` | Same as `BETTING_1` |
| Showdown | Automatic. The better poker hand wins the round. |

- When it's your turn, the client shows a numbered menu with only the moves that are legal right now. Type the number and press Enter. Type `Q` to quit (forfeit).
- Each player starts with **100 chips**. Bets go into the pot and the round winner takes the pot. A tied showdown gives each player back what they put in.
- A bet can't be more than the smaller of the two stacks, so every bet can be called. **All in** is capped at what your opponent can match. Facing a bet, it raises if you have more than the bet, which is the only way to raise.
- If either player is all in, the second betting phase is skipped.
- Two checks in a row, or a call, ends a betting phase. **Fold** gives the round to your opponent.
- If the server rejects a move, the client prints the `ERROR` and asks again.
- **First-player rule:** round 1 is 50/50. After that, the previous round's winner has a 40% chance of going first, and a tie resets it to 50/50.

### Winning the match

- A player who runs **out of chips** loses the match.
- The first player to win **3 rounds in a row** wins. A tied round resets both streaks.
- If nobody gets 3 in a row within **10 rounds**, the match is a draw.
- Choosing **Q** during a match forfeits it to the other player.

When the match ends, both clients show `GAME OVER` and close. The server shuts down on its own a few seconds later, so restart it for a new match.

## Disconnecting and reconnecting

| What happens | Server | Other player |
|---|---|---|
| Player's connection drops (Ctrl+C, closed window, link failure) | Logs the exception (`ConnectionResetError`, `BrokenPipeError`, or EOF), marks the seat `TEMPORARILY_DISCONNECTED`, logs the preserved state, starts a 60 s grace timer, and logs the time left every 15 s | Gets a `STATE_UPDATE` with `paused: true`. Any open move prompt is cancelled, and moves are refused with `GAME_PAUSED`. |
| Player reruns the client with the **same name** within 60 s | Re-attaches the new socket to the seat and sends `STATE_RESUME` to both players | Sees `STATE_RESUME`. Whoever's turn it was is prompted again. |
| Player doesn't return in time | Ends the match: `GAME_OVER`, reason `FORFEIT` | Wins by forfeit |

- Ctrl+C in the client closes the TCP connection with a reset (RST), which is what a crashed or cut-off client looks like to the server. It does **not** forfeit. Only `Q` forfeits.
- The server recognizes a returning player by name. It logs the IP but doesn't require it to match, because a CML client can get a new DHCP lease. Names must be unique when joining.
- If a link dies silently (no FIN or RST), TCP keepalive notices within about 25 s. A reconnect with the same name also takes over the stale seat right away.
- Anyone else who tries to join a paused match gets `RECONNECT_REJECTED`.

## Troubleshooting

| Problem | Fix |
|---|---|
| `[ERROR] Could not connect to ...` | Start the server first, and check that the `-i`/`-p` values match it. |
| `[ERROR] Unable to resolve DNS hostname` | Check the spelling and R1's DNS (`ip dns server`, `ip host server.hixon.edu 192.168.20.100`). Try `-i localhost` for a local test. |
| `[ERROR] Cannot listen on port ...` | A previous server is still running. Stop it with Ctrl+C, or find it with `lsof -i :8080` (or `netstat -tlnp` on Alpine) and kill it. |
| `python3: not found` on an Alpine node | `sudo apk add python3` (needs R1's NAT uplink). |
| Odd characters instead of card suits | Add `--ascii` to the client command. |
| `ERROR: GAME_FULL` | Expected: the server only takes 2 players. Restart the server for a new match. |
| `ERROR: NAME_TAKEN` | The other player already uses that name. Pick a different one. |
| `ERROR: RECONNECT_REJECTED` | A match is paused for a dropped player. Rejoin with that player's exact name. |
| A client seems frozen | It's waiting for the opponent's move, or the game is paused for a reconnect. Under CML impairment, each move can take a few hundred ms. |
