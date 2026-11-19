# Sprint 3 Execution Log

Recorded 2026-11-18 on localhost (127.0.0.1) with Python 3.14.7. One server and two clients each ran in their own terminal; the three transcripts are below. Player input is shown after each prompt.

The session shows both clients connecting at the same time, then 9 turns over 2 rounds. Round 1 has a BET, a CALL, two DRAWs, and two CHECKs, then the showdown. Round 2 has two CHECKs, then Player_2 quits during the draw and Player_1 wins by forfeit.

## Terminal 1: Server

```text
$ python3 server.py -p 5050
Poker server listening on 0.0.0.0:5050
Connection from ('127.0.0.1', 53242)
Player_1 is Bob from 127.0.0.1
Connection from ('127.0.0.1', 53243)
Player_2 is Alice from 127.0.0.1
Player_2 disconnected
Player_1 disconnected
Server shut down.
```

## Terminal 2: Client (Bob, Player_1)

```text
$ python3 client.py -i localhost -p 5050
====================
5-CARD DRAW POKER
====================
Enter your name: Bob
Connected to localhost (127.0.0.1:5050)

Players connected: 1/2
Waiting for opponent...

===================
GAME START
===================
You are: Player_1
First player: Player_1
Maximum rounds: 10
Starting chips: 100

Your hand:
[0] 7♣
[1] A♠
[2] Q♥
[3] 9♦
[4] 4♥


--- Game State ---
Round: 1
Active player: Player_1
Phase: BETTING_1
Pot: 0 | Bet to call: 0
Chips: 100 - 100
Last action: GAME_START
Score: 0 - 0
Streaks: 0 - 0

>>> YOUR TURN <<<
Your chips: 100
1. Check
2. Bet
3. All in (100)
4. Fold
Q. Quit (forfeits the match)
> 2
Bet amount (1-100): 10

--- Game State ---
Round: 1
Active player: Player_2
Phase: BETTING_1
Pot: 10 | Bet to call: 10
Chips: 90 - 100
Last action: Player_1 BET 10
Score: 0 - 0
Streaks: 0 - 0

Waiting for opponent to act...

--- Game State ---
Round: 1
Active player: Player_1
Phase: DRAW_PHASE
Pot: 20 | Bet to call: 0
Chips: 90 - 90
Last action: Player_2 CALL
Score: 0 - 0
Streaks: 0 - 0

>>> YOUR TURN <<<
Your chips: 90
1. Draw
Q. Quit (forfeits the match)
> 1
Card positions to replace (example: 0,2,4 or blank to keep all): 0,1

Your hand:
[0] J♥
[1] 5♥
[2] Q♥
[3] 9♦
[4] 4♥


--- Game State ---
Round: 1
Active player: Player_2
Phase: DRAW_PHASE
Pot: 20 | Bet to call: 0
Chips: 90 - 90
Last action: Player_1 DRAW
Score: 0 - 0
Streaks: 0 - 0

Waiting for opponent to act...

--- Game State ---
Round: 1
Active player: Player_1
Phase: BETTING_2
Pot: 20 | Bet to call: 0
Chips: 90 - 90
Last action: Player_2 DRAW
Score: 0 - 0
Streaks: 0 - 0

>>> YOUR TURN <<<
Your chips: 90
1. Check
2. Bet
3. All in (90)
4. Fold
Q. Quit (forfeits the match)
> 1

--- Game State ---
Round: 1
Active player: Player_2
Phase: BETTING_2
Pot: 20 | Bet to call: 0
Chips: 90 - 90
Last action: Player_1 CHECK
Score: 0 - 0
Streaks: 0 - 0

Waiting for opponent to act...

===================
ROUND OVER
===================
Winner: Player_2
Reason: SHOWDOWN
Winning hand: One Pair
Pot: 20
Chips: 90 - 110
Score: 0 - 1
Streaks: 0 - 1

Your hand:
[0] 10♦
[1] 10♣
[2] 9♠
[3] 8♣
[4] Q♦


--- Game State ---
Round: 2
Active player: Player_2
Phase: BETTING_1
Pot: 0 | Bet to call: 0
Chips: 90 - 110
Last action: NEW_ROUND
Score: 0 - 1
Streaks: 0 - 1

Waiting for opponent to act...

--- Game State ---
Round: 2
Active player: Player_1
Phase: BETTING_1
Pot: 0 | Bet to call: 0
Chips: 90 - 110
Last action: Player_2 CHECK
Score: 0 - 1
Streaks: 0 - 1

>>> YOUR TURN <<<
Your chips: 90
1. Check
2. Bet
3. All in (90)
4. Fold
Q. Quit (forfeits the match)
> 1

--- Game State ---
Round: 2
Active player: Player_2
Phase: DRAW_PHASE
Pot: 0 | Bet to call: 0
Chips: 90 - 110
Last action: Player_1 CHECK
Score: 0 - 1
Streaks: 0 - 1

Waiting for opponent to act...

====================
GAME OVER
====================
You won the match.
Winner: Player_1
Reason: FORFEIT
Rounds played: 2
Final score: 0 - 1
Final chips: 90 - 110
Disconnected.
```

## Terminal 3: Client (Alice, Player_2)

```text
$ python3 client.py -i localhost -p 5050
====================
5-CARD DRAW POKER
====================
Enter your name: Alice
Connected to localhost (127.0.0.1:5050)

Players connected: 2/2
Waiting for opponent...

===================
GAME START
===================
You are: Player_2
First player: Player_1
Maximum rounds: 10
Starting chips: 100

Your hand:
[0] 9♣
[1] 4♦
[2] 8♣
[3] 3♥
[4] 3♣


--- Game State ---
Round: 1
Active player: Player_1
Phase: BETTING_1
Pot: 0 | Bet to call: 0
Chips: 100 - 100
Last action: GAME_START
Score: 0 - 0
Streaks: 0 - 0

Waiting for opponent to act...

--- Game State ---
Round: 1
Active player: Player_2
Phase: BETTING_1
Pot: 10 | Bet to call: 10
Chips: 90 - 100
Last action: Player_1 BET 10
Score: 0 - 0
Streaks: 0 - 0

>>> YOUR TURN <<<
Your chips: 100
Bet to call: 10
1. Call (10)
2. All in (100)
3. Fold
Q. Quit (forfeits the match)
> 1

--- Game State ---
Round: 1
Active player: Player_1
Phase: DRAW_PHASE
Pot: 20 | Bet to call: 0
Chips: 90 - 90
Last action: Player_2 CALL
Score: 0 - 0
Streaks: 0 - 0

Waiting for opponent to act...

--- Game State ---
Round: 1
Active player: Player_2
Phase: DRAW_PHASE
Pot: 20 | Bet to call: 0
Chips: 90 - 90
Last action: Player_1 DRAW
Score: 0 - 0
Streaks: 0 - 0

>>> YOUR TURN <<<
Your chips: 90
1. Draw
Q. Quit (forfeits the match)
> 1
Card positions to replace (example: 0,2,4 or blank to keep all): 0,1

Your hand:
[0] 6♣
[1] 5♦
[2] 8♣
[3] 3♥
[4] 3♣


--- Game State ---
Round: 1
Active player: Player_1
Phase: BETTING_2
Pot: 20 | Bet to call: 0
Chips: 90 - 90
Last action: Player_2 DRAW
Score: 0 - 0
Streaks: 0 - 0

Waiting for opponent to act...

--- Game State ---
Round: 1
Active player: Player_2
Phase: BETTING_2
Pot: 20 | Bet to call: 0
Chips: 90 - 90
Last action: Player_1 CHECK
Score: 0 - 0
Streaks: 0 - 0

>>> YOUR TURN <<<
Your chips: 90
1. Check
2. Bet
3. All in (90)
4. Fold
Q. Quit (forfeits the match)
> 1

===================
ROUND OVER
===================
Winner: Player_2
Reason: SHOWDOWN
Winning hand: One Pair
Pot: 20
Chips: 90 - 110
Score: 0 - 1
Streaks: 0 - 1

Your hand:
[0] 4♥
[1] 8♠
[2] 2♠
[3] 10♠
[4] K♣


--- Game State ---
Round: 2
Active player: Player_2
Phase: BETTING_1
Pot: 0 | Bet to call: 0
Chips: 90 - 110
Last action: NEW_ROUND
Score: 0 - 1
Streaks: 0 - 1

>>> YOUR TURN <<<
Your chips: 110
1. Check
2. Bet
3. All in (90)
4. Fold
Q. Quit (forfeits the match)
> 1

--- Game State ---
Round: 2
Active player: Player_1
Phase: BETTING_1
Pot: 0 | Bet to call: 0
Chips: 90 - 110
Last action: Player_2 CHECK
Score: 0 - 1
Streaks: 0 - 1

Waiting for opponent to act...

--- Game State ---
Round: 2
Active player: Player_2
Phase: DRAW_PHASE
Pot: 0 | Bet to call: 0
Chips: 90 - 110
Last action: Player_1 CHECK
Score: 0 - 1
Streaks: 0 - 1

>>> YOUR TURN <<<
Your chips: 110
1. Draw
Q. Quit (forfeits the match)
> q
You left the game.
Disconnected.
```

## CLI argument and DNS error handling

`server.hixon.edu` has no DNS record on this development machine yet (Sprint 4 sets up the router DNS), so it shows the graceful failure path.

```text
$ python3 client.py -h
usage: client.py [-h] -i HOSTNAME -p PORT

Five-card draw poker client.

options:
  -h, --help            show this help message and exit
  -i, --hostname HOSTNAME
                        server DNS hostname (or IP address)
  -p, --port PORT       server TCP port (1024-65535)

examples:
  python3 client.py -i localhost -p 5050
  python3 client.py -i server.hixon.edu -p 5050
[exit status 0]

$ python3 server.py -h
usage: server.py [-h] -p PORT

Two-player five-card draw poker server. Listens on 0.0.0.0 at the given TCP
port.

options:
  -h, --help       show this help message and exit
  -p, --port PORT  TCP port to listen on (1024-65535)

example: python3 server.py -p 5050
[exit status 0]

$ python3 client.py -i localhost
usage: client.py [-h] -i HOSTNAME -p PORT
client.py: error: the following arguments are required: -p/--port
[exit status 2]

$ python3 client.py -i localhost -p 80
usage: client.py [-h] -i HOSTNAME -p PORT
client.py: error: argument -p/--port: port must be between 1024 and 65535, got 80
[exit status 2]

$ python3 server.py -p abc
usage: server.py [-h] -p PORT
server.py: error: argument -p/--port: port must be a number, got 'abc'
[exit status 2]

$ python3 client.py -i server.hixon.edu -p 5050
[ERROR] Unable to resolve DNS hostname 'server.hixon.edu' (nodename nor servname provided, or not known).
Please check your Cisco router DNS configuration ('ip dns server' / 'ip host') or verify domain spelling.
[exit status 1]

$ python3 client.py -i localhost -p 5999
====================
5-CARD DRAW POKER
====================
Enter your name: [ERROR] Could not connect to localhost (127.0.0.1) on port 5999. Is the server running?
[exit status 1]
```
