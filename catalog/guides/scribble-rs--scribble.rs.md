commit: 460317e3d19ad117f75d87d44fe590d6154a4902

**How it works.** One Go binary. The server owns the whole game; browsers send and receive JSON events over a WebSocket. State is only in memory, there is no database and no login. HTML, JS, CSS, sounds and word lists are embedded, so every change needs a rebuild. `internal/frontend/index.js` and `internal/frontend/lobby.js` are Go text templates (`{{.RootPath}}`, `{{.Translation.Get "key"}}`), plain browser JS without a bundler.

**Routes** (API in `internal/api/http.go:SetupRoutes`, pages in `internal/frontend/http.go:SetupRoutes`)
- `GET /` create form and public lobby list; `POST /lobby` creates from the form; `GET /lobby/{id}` joins and shows the game
- `GET|POST /v1/lobby` list public, create; `PATCH /v1/lobby[/{id}]` settings, owner only; `POST /v1/lobby/{id}/player` join; `GET /v1/lobby[/{id}]/ws` socket; `/v1/stats`, `/v1/metrics`, `/health`
- Cookies: `usersession` (who you are in a lobby), `lobby-id`, `username`.

**Data** (`internal/game/data.go:Lobby`, `internal/game/shared.go:Player`)
- `Lobby`: players in drawing order, `State` unstarted/ongoing/gameOver, `OwnerID`, `Round`, `CurrentWord`, `CustomWords`, `Wordpack`, `currentDrawing`, plus the embedded `EditableLobbySettings`. `Player.State`: guessing, drawing, standby (guessed, or idle), ready, spectating. Lowercase fields are not sent to browsers.
- All lobbies are in the slice in `internal/state/lobbies.go`. Lobbies without connected players are removed after about 75 to 165 seconds.

**Game flow** (`internal/game/lobby.go`)
- `HandleEvent` takes every browser event. `startGame` resets scores, then `advanceLobby` → `determineNextDrawer` → `advanceLobbyPredefineDrawer` ends a turn: drawer score, ranks, game over or next word choice (fixed 30 seconds). `selectWord` starts the drawing time and sets the number of hints by word length. `tickLogic` runs every second: early end, automatic word choice, hints, time over. `handleMessage` handles chat and guesses, `CheckGuess` in `internal/game/words.go` compares them.
- Send with `lobby.Broadcast(&Event{Type, Data})`, `broadcastConditional(event, filter)` or `lobby.WriteObject(player, event)`.

**Recipes**
- *New event or action:* a constant in `internal/game/shared.go`, a branch in `HandleEvent`, a branch in `internal/frontend/lobby.js:handleEvent`; the browser sends `socket.send(JSON.stringify({type: "…", data: …}))`. If somebody who joins or reloads must see the state too, add it to `ReadyEvent`, fill it in `generateReadyData` and use it in `handleReadyEvent`.
- *New player value:* an exported field with a json tag in `Player`; it then arrives with every `update-players`, `next-turn` and `ready`. Draw it in `internal/frontend/lobby.js:applyPlayers`. Reset it in `startGame`.
- *New lobby setting:* (1) field in `EditableLobbySettings`; (2) bounds in `internal/game/lobby.go:SettingBounds` and default values, bounds and the field of `LobbySettingDefaults` in `internal/config/config.go`; (3) a parser in `internal/api/createparse.go`; (4) read it in `postLobby` and `patchLobby` of `internal/api/v1.go` and in `internal/frontend/index.go:ssrCreateLobby` (three separate copies); (5) input in `internal/frontend/templates/index.html`; (6) if it can change later: input in `#lobbysettings-dialog` of `internal/frontend/templates/lobby.html`, `saveLobbySettings` and the `lobby-settings-changed` branch in `lobby.js`. A setting that only exists at creation can be a `Lobby` field set after `game.CreateLobby`.
- *Default values and limits only:* `internal/config/config.go:Default`, or environment variables, no code.
- *Words:* one word per line in `internal/game/words/en_us` and the other files there. New word list: a file, an entry in `WordlistData` (`words.go`) and one in `SupportedLanguages` (`lobby.go`), a flag in `internal/frontend/index.js:language_to_flag`. Lists hold no categories. "custom" uses only the words typed by the creator, separated by commas.
- *Scoring:* values in `ChillScoring` and `CompetitiveScoring`; a new mode also needs a case in `ParseScoreCalculation`, an entry in `SupportedScoreCalculations`, and the texts `<name>` and `<name>-alt`.
- *Texts:* `internal/translations/en_us.go`; other languages fall back to it. An unknown key panics while the page is rendered. Every key in another language must exist in English.
- *Game-over screen:* markup `#game-over-dialog` in `lobby.html`, list built in `handleReadyEvent` (first five ranks).
- *New page:* a template with `{{define "x"}}` in `internal/frontend/templates`, a handler like `internal/frontend/index.go:indexPageHandler`, a route in `SetupRoutes`. Put page JS in `internal/frontend/resources` and load it with `{{.WithCacheBust "x.js"}}`.
- *Lasting data* (history, leaderboard): nothing exists. The place to save results is the `GameOver` branch of `advanceLobbyPredefineDrawer`; pass a function in from outside, because `internal/game` must not import `internal/state` or `internal/api`.
- *Name and look:* `<title>` in `index.html`, `lobby.html` and `error.html`; `<img id="logo">` in `index.html`; colors in `internal/frontend/resources/root.css`; footer links in `internal/frontend/templates/footer.html`. Logo, background and favicon are not free to reuse: replace them.
- *Drawing colors:* buttons in `lobby.html` (two rows of 13) and the palette in `internal/frontend/resources/draw.js` must keep the same order; the network sends only the index.

**Settings** (environment or `.env`): `PORT` (8080), `NETWORK_ADDRESS`, `ROOT_PATH`, `ROOT_URL`, `LOBBY_SETTING_DEFAULTS_*` (`ROUNDS`, `DRAWING_TIME`, `MAX_PLAYERS`, `LANGUAGE`, …), `LOBBY_SETTING_BOUNDS_*`, `LOBBY_CLEANUP_INTERVAL`.

**Traps**
- Default limit is 2 players per IP address. Friends behind one router, or tests with three players from one machine, are refused: raise `LOBBY_SETTING_DEFAULTS_CLIENTS_PER_IP_LIMIT`.
- Drawing time cannot go below 60 seconds unless `MIN_DRAWING_TIME` is lowered.
- `HandleEvent` and `tickLogic` already hold the lobby mutex. Do not call `Synchronized` or `HasConnectedPlayers` inside them, that blocks forever.
- The CSP allows no inline script, no `onclick` and no outside hosts.
- `GET /lobby/{id}` checks the browser name (`isHumanAgent`), so curl gets no game page.
- The game starts when every connected player is ready, so one player alone can start it; the owner can force it.
- Two tabs in one browser share the cookie and are the same player.
- Names and messages come from users: use `innerText`, not `innerHTML`.
