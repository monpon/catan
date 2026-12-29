# Hexhold

A local multiplayer hex-trading board game. One computer hosts and shows the shared board (put it on a TV or screen-share it). Everyone else joins from a phone or laptop on the same network.

Pure Python 3 standard library plus plain HTML/JS. Nothing to install.

## Run

```bash
python3 run.py            # board opens at http://localhost:8000/
```

The console prints the URL players should open, e.g. `http://192.168.1.23:8000/play`. The lobby screen shows the same URL.

Options:

| flag | meaning |
|---|---|
| `--port 9000` | use another port |
| `--seed 42` | reproducible board |
| `--debug` | allow 1-player games and a "+5 each" resource button |
| `--no-browser` | don't open the board automatically |

### Tribes

Each player picks one of 10 tribes when joining and can switch while in the lobby. Each tribe can only be taken once. Every tribe has its own colors and its own settlement and city:

| Tribe | Settlement → City |
|---|---|
| Bloomhollow | mushroom house → mushroom cluster |
| Tidefolk | stilt hut → lighthouse |
| Frostpeak | igloo → ice spire |
| Emberkin | forge hut → lava-cone forge |
| Lumen | crystal shards → crystal spire |
| Skyweavers | yurt with flag → yurt camp |
| Sunspire | small ziggurat → temple ziggurat |
| Stonehorn | horned tower → keep |
| Mossguard | grass-roof hut → tree house |
| Cogwrights | gear workshop → clock tower |

All art is drawn in code (`hexhold/static/render.js`, `hexhold/static/tribes.js`) in a low-poly, flat-shaded style.

### Host setup

Before the game, the board screen doubles as the host setup screen. It shows the join link, the players who have joined, and the actual board you'll play on. From there you can:

- set points to win (5–15)
- set the hand limit on a 7 (5–12)
- turn the friendly bandit on or off. When on, the bandit can't target players with 2 or fewer VP.
- choose whether to keep 6s and 8s apart
- reshuffle the board

Settings lock when the game starts. "Back to setup" after a win keeps the players and the settings.

Start, settings, reshuffle and reset only work from the host machine itself (`localhost`). Phones get a 403, so open the board at `http://localhost:8000/` and not via the LAN IP.

If phones can't connect, allow the port through your firewall (`sudo ufw allow 8000`) and make sure everyone is on the same Wi-Fi.

To test alone, open `/play` in several tabs. Each tab is a separate player.

## Rules in this demo

- 19-hex board: wood, brick, sheep, wheat, ore and a desert. Number tokens are shuffled, and 6s and 8s never touch.
- Setup runs in snake order. Your second settlement pays its surrounding resources.
- On your turn you roll, and every hex with that number pays its adjacent settlements (1) and cities (2).
- Building costs:
  - Road: wood + brick
  - Settlement: wood + brick + sheep + wheat
  - City: 2 wheat + 3 ore
- Settlements must be 2+ edges apart and touch your road.
- On a 7, anyone holding more than 7 cards discards half. The roller then moves the bandit and steals a card. The bandit's hex produces nothing.
- Bank trades are 4:1, 3:1 with a generic harbor, or 2:1 with a matching harbor.
- **Development cards** (🐑🌾⛰️) come from a deck of 25: 14 Soldier, 2 Road Crew, 2 Windfall, 2 Market Corner and 5 Monument.
  - Soldier moves the bandit and steals. You can play it before rolling.
  - Road Crew gives 2 free roads.
  - Windfall gives you any 2 resources.
  - Market Corner names a resource and takes all of it from everyone.
  - Monument is 1 hidden VP.
  - You can play one card per turn, and not one you bought this turn.
- **Longest Road** (5+ segments) and **Largest Army** (3+ Soldiers) are worth 2 VP each. A tie doesn't take the award away, and an opponent's settlement can cut your road.
- **Trading between players:** on your turn you can offer cards to everyone. Others accept or decline on their phones, and you pick who to trade with.
- The first player to reach the target VP on their own turn wins. Hidden Monuments count.

Expansions plug in as optional modules (`hexhold/modules/`). The host turns them on in setup. None are installed yet; see the roadmap below.

## Roadmap

1. 5–6 players: large board, between-turn builds, event-card deck instead of dice
2. Sea module: ships, sea hexes, pirate, gold hexes, fog exploration, scenarios
3. Barbarian module: commodities, city improvements, knights, barbarian track, progress cards
4. Scenario pack: fishermen, rivers, caravans, barbarian raids
5. Explorers module: settler ships, missions, pirate lairs

## Layout

```
run.py                 entry point (server + LAN URL + opens board)
hexhold/board.py       hex geometry, tile/token/port generation
hexhold/engine.py      authoritative rules (pure, testable)
hexhold/server.py      HTTP + Server-Sent Events, one GameRoom
hexhold/static/        board.html (host), play.html (players), render.js (shared SVG)
hexhold/modules/       optional rule modules (expansions) + hook interface
tests/                 python3 -m unittest discover tests
e2e/                   Playwright browser run (see header of e2e/run.mjs)
```
