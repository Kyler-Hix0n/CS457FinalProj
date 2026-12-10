# Sprint 5 Report: Impairment Testing, Stateful Reconnection, Architecture, and Retrospective

**Project:** Two-Player Five-Card Draw Poker (CS457 Final Project)
**Author:** Kyler Hixon
**Repository:** https://github.com/Kyler-Hix0n/CS457FinalProj
**Video walkthrough:** `sprint_5_video_walkthrough.mp4` <!-- TODO: or paste a direct streamable URL here if the MP4 is too large for Git -->

Screenshots for this report are stored in `docs/sprint_5_images/`.

---

# Part A: Impairment & Stateful Reconnection Testing

## A.1 Test topology

| Node | Address | Role |
|---|---|---|
| kh-R1 Gi0/1 | 192.168.10.1 | Gateway, DHCP, and DNS for Subnet A (kh-Client1) |
| kh-R1 Gi0/2 | 192.168.11.1 | Gateway, DHCP, and DNS for Subnet B (kh-Client2) |
| kh-R1 Gi0/3 | 192.168.20.1 | Gateway for Subnet C (kh-Server) |
| kh-Server | 192.168.20.100 | `python3 server.py -p 8080`, resolved as `server.hixon.edu` |

All client-to-server game traffic crosses R1 and leaves through Gi0/3. Impairing the **R1 Gi0/3 ↔ kh-Server eth0** link therefore degrades the traffic of both players.

## A.2 CML link condition parameters

Applied to link `kh-R1-GigabitEthernet0/3 <-> kh-Server-eth0`:

| Parameter | Value |
|---|---|
| Latency | <!-- TODO --> 150 ms |
| Jitter | <!-- TODO --> 20 ms |
| Packet loss | <!-- TODO --> 8 % |

![CML link condition on Gi0/3](docs/sprint_5_images/01_cml_link_condition.png)
<!-- TODO: screenshot of the Link Conditioning pane showing the values above -->

Baseline vs. impaired round-trip time, measured with `ping -4 -c 10 server.hixon.edu` from kh-Client1:

```
TODO: paste ping output before the impairment (rtt min/avg/max)
TODO: paste ping output with the impairment (expect ~150 ms+ and some % packet loss)
```

## A.3 Wireshark link degradation analysis (`sprint_5_degraded_network.pcap`)

The capture was taken with CML's packet capture on the impaired Gi0/3 link while both players played several rounds, and one player was disconnected and reconnected. Display filter for game traffic: `tcp.port == 8080`.

### A.3.1 TCP retransmissions: `tcp.analysis.retransmission`

![Retransmissions](docs/sprint_5_images/02_wireshark_retransmissions.png)
<!-- TODO: annotate one retransmitted segment: the original frame number, the retransmitted frame number, and the time between them -->

TODO: one paragraph. Example: *Frame N carried a `STATE_UPDATE` from the server (192.168.20.100:8080 → client). It was dropped by the link condition, so no ACK came back. After the retransmission timeout (about X ms), the server re-sent the same bytes (same sequence number) in frame M, which Wireshark flags as `[TCP Retransmission]`. Count of retransmissions in the trace: K (Statistics → Expert Information).*

### A.3.2 Duplicate ACKs and out-of-order segments: `tcp.analysis.duplicate_ack || tcp.analysis.out_of_order`

![Duplicate ACKs](docs/sprint_5_images/03_wireshark_dup_acks.png)
<!-- TODO: annotate the dup-ACK run and the gap in sequence numbers that caused it -->

TODO: one paragraph. Example: *When the server sent several messages back to back (`ROUND_OVER`, `HAND`, `STATE_UPDATE` at a round change), one segment was lost. The client kept receiving the later segments and answered each with the same ACK number (the first missing byte), which Wireshark labels `[TCP Dup ACK N#k]`. The sender then filled the gap with a fast retransmission or after the RTO.* Because `TCP_NODELAY` is on, each game message is its own segment, so a burst like this puts several segments in flight.

### A.3.3 Timeouts and RTT delays

![RTT / delta time](docs/sprint_5_images/04_wireshark_rtt.png)
<!-- TODO: View → Time Display Format → Seconds Since Previous Displayed Packet, or add the tcp.analysis.ack_rtt column -->

TODO: one paragraph. Example: *Filtering `tcp.analysis.ack_rtt` and adding it as a column shows ACK RTTs between about 130 ms and 190 ms (150 ms ± 20 ms jitter), compared with under 5 ms before the impairment. Retransmissions after a loss arrive one RTO later (≥ 200 ms on Linux), so a single dropped game message delays that move by roughly RTT + RTO. The game still works correctly because TCP delivers the bytes in order, and the newline framing in `protocol.receive_messages()` reassembles messages that arrive late or split.*

Optional supporting views: *Statistics → TCP Stream Graphs → Round Trip Time* and *Statistics → Expert Information*.

## A.4 Stateful disconnect and reconnect: console logs

Procedure: in the middle of a hand, Ctrl+C was pressed in kh-Client1. The client closes its socket with an RST (`SO_LINGER` 0), the same thing the server sees when a client crashes or its link resets. kh-Client1 then re-ran the same command within the 60 s grace period.

### A.4.1 Server console (kh-Server)

```
TODO: paste the server log. It should contain lines like:
[ERROR] ConnectionResetError from Player_1: [Errno 104] Connection reset by peer
[DISCONNECT] Player_1 (Kyler) dropped: ConnectionResetError caught ([Errno 104] Connection reset by peer)
[STATE] Player_1 marked TEMPORARILY_DISCONNECTED. Game state preserved in memory: round 2/10, phase BETTING_1, turn Player_2, pot 20, chips P1=90 P2=90, score 1-0
[STATE] Holding seat for 60s grace period. Game paused until Player_1 reconnects.
[STATE] Waiting for Player_1 to reconnect: 44s left. Preserved: ...
[RECONNECT] Player_1 (Kyler) re-attached from 192.168.10.x. Restoring: round 2/10, ...
[RECONNECT] STATE_RESUME sent to Player_2, Player_1. Game resumed.
```

### A.4.2 Disconnecting client (kh-Client1)

```
TODO: paste the Ctrl+C output ("Connection aborted. The server keeps your seat ...")
```

### A.4.3 Remaining client (kh-Client2)

```
TODO: paste the STATE_UPDATE showing "Player_1 disconnected. Waiting up to 60s for reconnect...",
"Status: Player_1 is TEMPORARILY_DISCONNECTED", and "Game paused", then the STATE_RESUME block
```

### A.4.4 Reconnected client (kh-Client1)

```
TODO: paste the STATE_RESUME output: same hand, same chips, same score, same active player
```

### A.4.5 State comparison

| Field | Before drop | After `STATE_RESUME` |
|---|---|---|
| Round | TODO | TODO |
| Phase | TODO | TODO |
| Active player (turn) | TODO | TODO |
| Pot | TODO | TODO |
| Chips P1 / P2 | TODO | TODO |
| Score (round wins) P1 / P2 | TODO | TODO |
| Player_1 hand | TODO | TODO |

### A.4.6 Edge cases verified

| Case | Expected behavior | Result |
|---|---|---|
| Remaining player tries to move while paused | `ERROR GAME_PAUSED`, state unchanged | TODO |
| A third client joins with a different name while paused | `ERROR RECONNECT_REJECTED` | TODO |
| Dropped player does not return within 60 s | `GAME_OVER`, reason `FORFEIT`, to the remaining player | TODO |
| Player presses `Q` | Intentional `DISCONNECT`: immediate forfeit, not a pause | TODO |
| Reconnect while the old connection still looks open (link pulled, no FIN/RST) | New socket takes over the seat, `STATE_RESUME` to both | TODO (optional) |

---

# Part B: Architectural Choices & Project Retrospective

## B.1 Concurrency model: threads vs. selectors

**Choice:** one thread per client connection on the server, all shared game state behind one `threading.Lock` (`game_lock`), and a main thread that runs the accept loop and the reconnect grace timer. The client uses two threads: a receive thread that prints server messages as they arrive, and a main thread that owns the keyboard and is handed turn requests through a `queue.Queue`.

**Why threads fit this game:**

- **Fixed, tiny concurrency.** A match has exactly two players, plus at most a few short-lived extra connections (a reconnecting player, a rejected third client). The usual objection to thread-per-connection, one OS thread per socket at thousands of connections, doesn't apply at this scale.
- **Blocking code stays linear.** Each worker reads `recv()` → frame → validate → act, top to bottom. With `selectors`, the same logic becomes callbacks with explicit per-socket state (partial buffers, half-sent output queues), which is more code to get right for no gain at two clients.
- **The game is turn-based and its updates are small**, so the lock is held briefly and never contended for long. Python's GIL also doesn't matter here: the workers spend almost all their time blocked in I/O, which releases the GIL.

**Trade-off evaluation:**

| Concern | Threads (chosen) | `select` / `selectors` |
|---|---|---|
| Resource overhead | One OS thread and stack per connection (~8 MB virtual, little resident). Fine for 2–5 sockets. | One thread for all sockets. Scales to thousands. |
| Context switching | The kernel switches between blocked workers. Negligible at this message rate. | None between clients. The event loop dispatches in user space. |
| Synchronization | Needs a mutex: `game_lock` guards `game`, `players`, `identities`, `reconnect_deadlines`, and `state_seq`. Every send happens under the lock, so two threads never interleave bytes on one socket. | No locks: one thread owns all state. |
| State isolation | Per-connection data (framing buffer, assigned `player_id`) is a local variable in that worker. Shared state is explicit and in one place. | Per-connection state must be stored in a dict keyed by socket. |
| Blocking risk | A slow `sendall()` under the lock delays the other player. Bounded by a 30 s socket timeout, and a failed send goes through the disconnect path. | A slow peer never blocks others if writes are non-blocking with output buffers, but that has to be built by hand. |
| Failure handling | An exception in one worker ends that connection only. `finally` routes it to `handle_disconnect()`. | One unhandled exception in the loop can take down every connection. |
| Scalability | Poor past hundreds of clients. Would need many rooms and a thread pool. | Good. The natural next step for a multi-room server. |

**Key design rules that made threads safe** (details in `sprint_2_concurrency.md`):

1. Never hold `game_lock` while blocked in `recv()`. Only the processing of a complete message is locked.
2. Validate first, mutate second, broadcast third, all inside one critical section, so a rejected move never changes state and both players see updates in the same order (each `STATE_UPDATE` carries a `seq`).
3. Disconnect handling is idempotent: `_disconnect_locked()` only acts if `players[role]` is still *that* socket. This prevents double forfeits when EOF and a failed send detect the same drop, and keeps an old worker from evicting a player who already reconnected.
4. The grace timer runs on the main thread (`expire_reconnects()` about once a second) rather than one timer thread per drop, so there's only one place that can end a match on timeout.

**Client threading** was changed in Sprint 5. Previously `input()` ran on the receive thread, so a player sitting at the move prompt didn't see "opponent disconnected" until they typed something. Now the receive thread only prints and posts turn requests. The keyboard thread prompts with a `select()`-polled stdin, and a *turn token* cancels a prompt as soon as the state it was built from is stale (pause, resume, game over).

## B.2 Library choices and rationale

Standard library only, so every CML Alpine node needs nothing beyond `apk add python3`.

| Library | Used in | Why |
|---|---|---|
| `socket` | server, client, protocol | TCP over IPv4 (`AF_INET`, `SOCK_STREAM`): reliable, ordered delivery, so the game never sees reordered moves even under 8% loss. Also used for DNS resolution (`gethostbyname`) and socket options: `SO_REUSEADDR` for quick server restarts, `TCP_NODELAY` so small game messages aren't held back by Nagle's algorithm under high RTT, `SO_KEEPALIVE` plus `TCP_KEEPIDLE/INTVL/CNT` to notice a silently dead peer in about 25 s, and `SO_LINGER` 0 so client Ctrl+C sends an RST. |
| `threading` | server, client | Worker thread per connection; `Lock` for game state and console output; `Event` to stop the accept loop at game over. |
| `queue` | client | Thread-safe handoff of turn requests from the receive thread to the keyboard thread. |
| `select` | client | Poll stdin with a timeout so a move prompt can be cancelled when the state changes. |
| `json` | protocol | Human-readable, self-describing messages (`msg_type`, `player_id`, `payload`, `timestamp`) that are easy to read in Wireshark's "Follow TCP Stream". |
| `argparse` | server, client, protocol | Required `-i`/`-p` flags, optional `-n`, `--ascii`, `-g`, automatic `-h`, and consistent usage errors (exit 2). `port_number()` is a custom `type=` validator. |
| `time` | server, protocol | Message timestamps (`time.time()`), and `time.monotonic()` for reconnect deadlines so a wall-clock change can't shorten or extend the grace period. |
| `struct` | client | Packs the `linger` struct for `SO_LINGER`. |
| `sys`, `os` | client | Exit codes, stdin/TTY detection, and the POSIX check for `select()` on stdin. |
| `random` | game | Deck shuffle and the weighted first-player rule. |
| `collections.Counter` | game | Rank counting for hand evaluation (pairs, trips, full house, quads). |

## B.3 Project retrospective

### What went right

- **A clear protocol from Sprint 1 held up.** LF-terminated JSON with a fixed envelope meant framing never had to change. Adding `STATE_RESUME` in Sprint 5 was just one more message type, and the byte-buffered framing already handled segments that arrive split or late under impairment.
- **Server-authoritative design.** The server assigns roles from the socket, ignores the client-supplied `player_id`, and checks every action against phase, turn, and chip limits. Clients only show what's legal; the server is the judge.
- **State lives in one object.** Because the whole match is the `PokerGame` instance, preserving state on disconnect meant *not deleting anything*: drop the socket, keep the object, and send the same object back on resume.
- **Network deployment.** DNS-based server discovery (`server.hixon.edu` from R1) meant the same command works locally (`-i localhost`) and in CML without editing code.
- **Resilience mechanisms tested under real impairment.** TCP absorbed loss and latency. The application layer only had to handle the cases TCP can't hide: a peer that disappears, and a player who comes back.

### What could be improved

- **Identity is just a name.** Anyone who types a dropped player's name within 60 s can take the seat. A random session token issued in `GAME_START` and stored by the client would make reconnection secure. I chose name-only matching because CML clients can get a new DHCP address, and the earlier name+IP rule could lock a legitimate player out.
- **Single match per server process.** The server exits after one match. Rooms (a dict of `PokerGame` objects, each with its own lock) would allow concurrent matches. At that point, switching to `selectors` or `asyncio` would be worth it.
- **One global lock.** Simple and correct for two players, but a slow send to one player still delays the other. Per-connection outbound queues with a writer thread (or non-blocking writes) would remove that.
- **No application-level heartbeat.** Silent link failure relies on TCP keepalive (~25 s). A small `PING`/`PONG` would detect it faster and could show the measured RTT in the client.
- **Roadblocks:** the hardest bug was the client calling `input()` on its network thread, which hid disconnect notices until the player pressed Enter. Separating display from input, and adding prompt cancellation, fixed it. Under CML impairment, a single lost segment can add a few hundred ms per move. It's playable, but a turn-based game is the right fit for that kind of link.
- **Testing.** Most testing was manual or scripted end-to-end runs. A `unittest` suite for `game.py` hand ranking and `protocol.py` validation would catch regressions faster.
