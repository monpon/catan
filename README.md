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

All art is low-poly, flat-shaded SVG sprites in `hexhold/static/sprites/` (see "Art: sprite files" below). Each terrain has several looks (pine forest, broadleaf grove, autumn wood, logging camp; clay pits, red canyon, brickworks, quarry; pasture, flower meadow, shepherd's hill, rolling hills; striped fields, windmill farm, barnyard, harvest; peaks, mine, crystal crags, frosted heights; dunes, mesa, ruins), picked per tile so neighbours of the same terrain differ.

### Host setup

Before the game, the board screen doubles as the host setup screen. It shows the join link, the players who have joined, and the actual board you'll play on. From there you can:

- set points to win (5–15)
- set the hand limit on a 7 (5–12)
- turn the friendly bandit on or off. When on, the bandit can't target players with 2 or fewer VP.
- choose whether to keep 6s and 8s apart
- choose the island size: Auto, 19, 30 or 37 hexes. Auto uses 30 for 5–6 players and 37 for 7–8.
- turn between-turn builds Auto/On/Off. Auto turns them on for 5–6 players.
- choose production by 🎲 dice or 🃏 event cards. The 36-card deck has exact dice odds.
- switch on expansions, along with their own settings
- add computer players (🤖 Easy / Normal / Hard), switch a bot's level (E N H) or remove it (✕), and set the bot speed (Slow / Normal / Fast). See "Bots" below.
- reshuffle the board (tiles glide to their new spots; changing the island size zooms the map, new tiles drop in from the top and removed ones fly off)

Settings lock when the game starts. "Back to setup" after a win keeps the players and the settings.

Start, settings, reshuffle and reset only work from the host machine itself (`localhost`). Phones get a 403, so open the board at `http://localhost:8000/` and not via the LAN IP.

If phones can't connect, allow the port through your firewall (`sudo ufw allow 8000`) and make sure everyone is on the same Wi-Fi.

To test alone, open `/play` in several tabs. Each tab is a separate player.

### Bots

Bots take a seat like anyone else and play on the server, pausing a moment before each move. Mix them with people or seat only bots (2+) and watch. They handle every phase, including all the expansions: discards, bandit, trades, gold, aqueduct picks, caravan votes, ships, knights, vessels.

- **Easy**: loose placements, rarely trades, plays cards only by chance.
- **Normal**: scores spots by production and variety, saves toward a goal, trades with the bank and answers offers.
- **Hard**: also weighs scarce resources and harbors, plans roads to the best open spot, trades down before a 7, chases Largest Army, and won't help a player who is about to win.

When you offer a trade, bots answer right away. Their own offers stay open about 7 seconds so people can answer.

`python3 simulate.py` plays bot-only games in parallel, across every expansion and 3–8 players, and reports any that stall (84 games in about 5 s on 16 cores). Options: `--modules sea,raiders --players 4 --games 20 --levels hard,normal`.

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

### 5–8 players

Up to 8 can join, and the island grows automatically:
- 5–6 players: 30 hexes, with 2 deserts, 28 tokens and 11 harbors.
- 7–8 players: 37 hexes, with 2 deserts, 35 tokens (only six red numbers, so they stay apart) and 13 harbors. The development deck grows to 34 cards.

You can also pick the size yourself in setup. After each turn, every other player in seat order gets a **between-turn build window**. In it they can build or buy a card, but they can't trade or play cards. With 7–8 players these windows are always on.

### Expansion: Open Waters (sea module)

Expansions plug in as optional modules (`hexhold/modules/`), and the host turns them on in setup. Open Waters puts the islands in open sea:

- **Ships** cost wood + sheep (15 each). They sit on sea edges and extend in lines from your settlements.
  - In setup, your second link can be a ship.
  - Road Crew can lay ships too.
  - Once per turn you may move the ship at the open end of a line. A ship built this turn can't move.
  - Ships count toward Longest Road. A road and a ship only join at your own settlement or city.
- **Gold hexes** produce a resource of your choice.
- **New islands:** your first settlement on each island other than your home island earns a bonus. The default is +2 VP; the host sets 0–3.
- **The pirate** sails the sea. On a 7 or a Soldier, you may move it instead of the bandit and rob someone with a ship next to it. Ships can't be built or moved next to it.
- **Maps**, all random every game:
  - Isles: start on the home island, then sail to the far isles.
  - Scattered: start on any island.
  - Fog: the far side is hidden. Building a road or ship next to a fog hex reveals it, and land or gold pays the explorer 1 card.
- Try 12–13 points to win.

On a phone, the board zooms to the spots where you can place.

### Expansion: Raiders & Guilds

You can't combine this with Open Waters (yet). Try 13 points to win.

- **The opening:** your second placement is a city.
- **Commodities:** cities on forest, pasture and mountain hexes yield the resource plus a commodity: 📜 paper, 🧶 cloth or 🪙 coin. Commodities count toward your hand limit and trade 4:1 or 3:1.
- **Guilds:** Science (paper), Trade (cloth) and Politics (coin) each have levels 1–5, and level n costs n commodities.
  - Level 3 unlocks a perk:
    - Aqueduct: a roll that pays you nothing gives you 1 resource of your choice.
    - Guild Hall: trade commodities 2:1.
    - Citadel: you can promote knights to mighty.
  - The first player to reach level 4 gets that guild's metropolis (+2 VP), which raiders can't pillage. Reaching level 5 first takes a metropolis from a player still at level 4.
- **Knights:**
  - Raising one costs 🐑⛰️. Ranks are basic, strong and mighty, and promoting costs 🐑⛰️.
  - Activating a knight costs 🌾.
  - From the turn after it's activated, a knight can ride along your roads (pushing away weaker rival knights) or chase the bandit off a hex it touches. Either action rests it again.
  - Knights block rival roads like towns do.
- **Event die:** every roll adds one.
  - A ⛵ face moves the raiders one step closer; it takes 7 steps for them to land.
  - On landing, raid strength is the number of cities on the board, and defense is the total rank of all active knights.
  - If defense loses, the players who contributed least each lose a city.
  - If defense wins, the top defender gets +1 VP.
  - After every raid, all knights rest.
  - The bandit stays parked until the first raid.
- **Progress cards** replace development cards. A gate face in a guild's color lets each player with that guild draw one, if the red die ≤ their level + 1.
  - You can hold at most 4.
  - There are 54 cards over 3 decks, with original names: Steady Hand, Pulley, Mason, Irrigation, Deep Shafts, Herbalist, Surveyors, Armorer, Cartographer, Caravan Master, Market Day, Guild Levy, Fleet Charter, Harbor Exchange, Merchant, Abbot, Turncoat, Envoy, Ambush, Unrest, Informant, Rally and Feast.
  - Printing Press and Charter are VP cards and score as soon as they're drawn.
  - The phone guides you through each card's choices.
- **City walls** (🧱🧱) give +2 hand limit each, with at most 3. A pillaged city loses its wall.

### Scenario pack (one at a time, on the classic island)

- **Fishing Grounds**
  - The desert is a lake that pays on 2, 3, 11 and 12. Six shoals (4–10) sit off the coast.
  - Towns on them catch fish tokens worth 1–3. Spend fish on your turn:
    - 2: send the bandit off the island
    - 3: steal a card
    - 4: take a resource
    - 5: build a free road
    - 7: take a development card
  - Whoever fishes up the **old boot** needs 1 extra point to win. They can pass it to anyone with at least as many points.
- **River Towns**
  - Two rivers cross the island. A road over one is a bridge (🧱🧱🌲). You can't build bridges in the opening.
  - Bridges and towns on the banks pay 🪙 coins. Everyone starts with 3.
  - 2 coins buy a resource. The richest player gets +1 VP and the poorest −2 VP, with ties shared and nothing if everyone is even.
- **Caravan Trail**
  - The desert is an oasis with three camel trails.
  - Every new settlement or city starts a vote. Everyone secretly bids 🐑/🌾 and pays their bid. The highest bidder extends a trail by one camel, with ties going to the builder.
  - Each town beside a camel is +1 VP, and a road under a camel counts double for Longest Road.

### Expansion: Voyagers & Lairs (needs Open Waters, which the lobby turns on for you)

- **Vessels** cost 🌲🐑🐑, with 3 each. You launch them from your coastal towns, and each one sails up to 4 sea edges per turn.
  - A vessel launched this turn waits until next turn.
  - Sailing past fog reveals it.
  - Vessels can't pass next to the pirate, and the pirate can rob their owners.
- At one of your towns a vessel takes on up to 2 cargo:
  - 🏠 **Settler** (settlement cost): unload it on any free shore corner to found a settlement, with no road needed. The new-island bonus still applies.
  - ⚔️ **Crew** (🐑⛰️): sail next to a **pirate lair** and storm it. Crews stay at the lair until enough have arrived for it to fall. Then the biggest contributor(s) get +2 VP, and every crew pays its owner a gold pick.

## Art: sprite files

Every picture is one SVG file you can open and redraw in Inkscape, Figma or a text editor:

```
hexhold/static/sprites/
  props/    terrain scenery: pine, tree-autumn, windmill, mesa, crystals, flowers-pink, ...
  tribes/   each tribe's settlement and city: bloom-settlement.svg, bloom-city.svg, ...
  pieces/   bandit, pirate-ship, ship, knight-1..3 (+ -idle), wall, banner, merchant, camel, lair, cargo
  icons/    res-wood ... res-coin (hand cards, harbors), fish
```

- **Anchor:** (0,0) in a file is where the thing stands on the board. The game draws every sprite at "size 100", so a pine about 80 units tall stands about 80% of a tile unit high. Keep the viewBox around the drawing; the game uses it to frame icons.
- **Player colours:** ship, knight, banner and merchant paint with `style="fill: var(--main)"` / `var(--accent)` (and `color-mix(...)` for shades). The game fills in the owner's colours, so one file serves every player.
- **Animation:** use SMIL (`<animate>`, `<animateTransform>`), as the windmill, smoke and sparkle do; it keeps running inside the board.
- **New files:** the server bundles every file into `/sprites.svg` on each page load, so just refresh after editing. File names must be unique across folders. A new terrain look is one more entry in `VARIANTS` in `render.js` naming the sprite (`["tree", x, y, size, flip, "autumn"]` uses `tree-autumn.svg`).
- **Tests:** `tests/test_sprites.py` checks every file parses, and that each sprite the game asks for exists.

Tiles, ground patches, roads, number tokens and dice are still drawn by code, because their shape follows the board geometry.

## Roadmap

1. ✅ 5–6 players: large board, between-turn builds, event-card deck instead of dice
2. ✅ Sea module: ships, sea hexes, pirate, gold hexes, fog exploration, maps
3. ✅ Barbarian module (Raiders & Guilds): commodities, guilds, knights, raids, progress cards
4. ✅ Scenario pack: Fishing Grounds, River Towns, Caravan Trail
5. ✅ Explorers module (Voyagers & Lairs): vessels, settlers, crews, pirate lairs

## Layout

```
run.py                 entry point (server + LAN URL + opens board)
hexhold/board.py       hex geometry, tile/token/port generation
hexhold/engine.py      authoritative rules (pure, testable)
hexhold/server.py      HTTP + Server-Sent Events, one GameRoom (plus the bot thread)
hexhold/bots.py        computer players (easy / normal / hard)
simulate.py            parallel bot-only games: stall check + level comparison
hexhold/static/        board.html (host), play.html (players), render.js (shared SVG renderer)
hexhold/static/sprites/  all artwork as SVG files (props, tribes, pieces, icons)
hexhold/modules/       optional rule modules (expansions) + hook interface
tests/                 python3 -m unittest discover tests
e2e/                   Playwright browser runs: run.mjs (3 players), six.mjs (6 players), eight.mjs (8 players), sea.mjs (Open Waters), raiders.mjs (Raiders & Guilds), scenarios.mjs (scenario pack), voyagers.mjs (Voyagers & Lairs), morph.mjs (tile animation), bots.mjs (bots in the lobby and in play)
```
