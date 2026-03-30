---
name: othello
description: >
  Play Othello (Reversi) against Claude Code. Launches a local HTTP server
  with a browser-based board UI. The user clicks to place stones in the browser,
  and Claude Code reads the board via JSON API to calculate and play its moves.
  Use this skill when the user asks to play Othello, Reversi, a board game,
  or wants to play against Claude.
---

# Othello (Reversi) — Play against Claude Code

Launch a local HTTP server and play Othello through the browser and curl (JSON API).
The user places stones in the browser; Claude Code reads the board via the API and responds.

## Prerequisites

- Python 3.9+ (standard library only)

## Game Flow

### Step 1: Start the Server

```bash
PORT=3119
SCRIPTS_DIR="$SKILL_DIR/scripts"

# Clean up any existing process
python "$SCRIPTS_DIR/othello_server.py" --port $PORT &
SERVER_PID=$!

# Wait for the ready file (up to 10 seconds)
READY_FILE="$(python -c "import tempfile; print(tempfile.gettempdir())")/othello_${PORT}.ready"
for i in $(seq 1 20); do
  [ -f "$READY_FILE" ] && break
  sleep 0.5
done
```

The browser will automatically open `http://127.0.0.1:3119`.

### Step 2: Game Loop

Claude Code plays as **white** (second). The user plays as **black** (first).

Loop flow:

1. Fetch the board state with `GET /state`
2. Check `current_player`
3. If it's your turn (white), calculate the best move and play it with `POST /move`
4. If it's the user's turn (black), wait (poll every 1-2 seconds)
5. Repeat until `game_over` is `true`

```bash
# Fetch board state
curl -s http://127.0.0.1:$PORT/state

# Place a stone (e.g., white at row=2, col=3)
curl -s -X POST http://127.0.0.1:$PORT/move \
  -H "Content-Type: application/json" \
  -d '{"row": 2, "col": 3, "player": "white"}'

# Check game status
curl -s http://127.0.0.1:$PORT/status
```

### Step 3: AI Strategy (Claude Code's Thinking)

Claude Code selects moves using the following strategy:

#### Position Evaluation Table
Each cell on the board is assigned a weight. Corners are the most valuable; cells adjacent to corners are dangerous.

```
 100  -20   10    5    5   10  -20  100
 -20  -40   -5   -5   -5   -5  -40  -20
  10   -5    5    3    3    5   -5   10
   5   -5    3    3    3    3   -5    5
   5   -5    3    3    3    3   -5    5
  10   -5    5    3    3    5   -5   10
 -20  -40   -5   -5   -5   -5  -40  -20
 100  -20   10    5    5   10  -20  100
```

#### Evaluation Concepts
- **Corners**: Highest priority. Once captured, they can never be flipped
- **C-squares & X-squares (adjacent to corners)**: High risk of giving the opponent a corner — avoid these
- **Edges**: Tend to become stable stones; moderate value
- **Stone count**: In early/mid game, prioritize position over count. In endgame, maximize captures
- **Mobility**: Prefer positions where you have many options and your opponent has few

#### Move Selection Algorithm
1. Get the list of valid moves from `valid_moves`
2. Look up each move's position weight from the evaluation table
3. Also consider the opponent's valid move count after each candidate move (fewer is better)
4. Select the move with the highest combined score

The calculation Claude Code performs internally:
```
score(move) = position_weight[row][col] + mobility_bonus
mobility_bonus = (my_moves_after - opponent_moves_after) * 5
```

If a corner is available, take it immediately (skip other calculations).

### Step 4: Game End

When `GET /status` returns `game_over: true`:

1. Check the result and report it to the user
2. Shut down the server:
   ```bash
   curl -s -X POST http://127.0.0.1:$PORT/shutdown
   ```

## API Reference

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Browser UI (HTML) |
| `/state` | GET | Board state (board, current_player, valid_moves, scores, game_over, etc.) |
| `/move` | POST | Place a stone: `{"row": int, "col": int, "player": "black"\|"white"}` |
| `/status` | GET | Game status: `{"game_over": bool, "winner": str, "reason": str}` |
| `/shutdown` | POST | Shut down the server |

### `/state` Response Example

```json
{
  "board": [[0,0,...], ...],
  "current_player": "black",
  "human_color": "black",
  "ai_color": "white",
  "valid_moves": [{"row": 2, "col": 3}, ...],
  "scores": {"black": 2, "white": 2},
  "game_over": false,
  "winner": null,
  "reason": null,
  "last_move": null,
  "move_count": 0
}
```

Board values: 0 = empty, 1 = black, 2 = white

## Notes

- The server binds to `127.0.0.1` only (no external access)
- Recommended polling interval: 1 second for the browser, 1-2 seconds for Claude Code
- During the user's turn, wait and keep polling until the board changes
- Passes (no valid moves) are handled automatically by the server
- If neither player has valid moves, the game ends automatically
