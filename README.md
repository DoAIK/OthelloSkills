# Othello (Reversi) — Play against Claude Code

A skill that lets you play Othello (Reversi) against Claude Code through a browser-based UI. Claude Code runs a local HTTP server, renders the game board in your browser, and plays as your opponent using a positional strategy with mobility analysis.

![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)
![License](https://img.shields.io/badge/license-Apache%202.0-green)
![Standard Library Only](https://img.shields.io/badge/dependencies-none-brightgreen)

## How It Works

1. Claude Code starts a local HTTP server (Python, stdlib only)
2. A game board opens in your browser
3. **You** play as Black (first move) by clicking the board
4. **Claude Code** plays as White, reading the board state via JSON API and calculating its best move
5. The game continues until neither player can move

```
You (Browser)                  Claude Code (CLI)
    |                               |
    |--- click on board ----------->|
    |                               |--- GET /state
    |                               |--- calculate best move
    |                               |--- POST /move
    |<-- board updates via polling --|
```

## Installation

### Claude Code CLI

```bash
# Navigate to your project or any directory
claude

# Inside Claude Code, just say:
> Let's play Othello
```

If the skill is installed, Claude Code will automatically detect the trigger and start the game.

### Manual Installation

Copy the `othello/` folder into your Claude Code skills directory:

```
~/.claude/skills/othello/
├── SKILL.md            # Skill instructions for Claude Code
├── README.md           # This file
├── LICENSE.txt         # Apache 2.0
└── scripts/
    ├── othello_server.py   # Game server (Python, stdlib only)
    └── othello.html        # Browser UI
```

## Prerequisites

- **Python 3.9+** (standard library only — no pip install needed)
- A modern web browser

## Features

### Browser UI
- Dark theme with green felt board
- Real-time score display
- Turn indicator (YOUR TURN / AI THINKING / GAME OVER)
- Valid move hints (translucent circles)
- Last move highlight (gold glow)
- Coordinate labels (a-h, 1-8)

### Claude Code AI Strategy

Claude Code uses a **positional weight table** combined with **mobility analysis** to choose moves:

#### Position Weights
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

- **Corners (100)**: Highest priority — once captured, they can never be flipped
- **C-squares & X-squares (-20, -40)**: Dangerous — risk giving the opponent a corner
- **Edges (10)**: Tend to become stable stones
- **Mobility bonus**: Prefer moves that maximize your options and minimize your opponent's

#### Move Selection
```
score(move) = position_weight[row][col] + mobility_bonus
mobility_bonus = (my_moves_after - opponent_moves_after) * 5
```

Corners are captured immediately when available (skipping other calculations).

## API Reference

The game server exposes a JSON API on `http://127.0.0.1:3119`:

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Browser UI (HTML) |
| `/state` | GET | Full board state (board, current_player, valid_moves, scores, game_over) |
| `/move` | POST | Place a stone: `{"row": int, "col": int, "player": "black"\|"white"}` |
| `/status` | GET | Game status: `{"game_over": bool, "winner": str, "reason": str}` |
| `/shutdown` | POST | Graceful server shutdown |

### Example: `/state` Response

```json
{
  "board": [[0, 0, 0, 0, 0, 0, 0, 0], ...],
  "current_player": "black",
  "human_color": "black",
  "ai_color": "white",
  "valid_moves": [{"row": 2, "col": 3}, {"row": 3, "col": 2}],
  "scores": {"black": 2, "white": 2},
  "game_over": false,
  "winner": null,
  "reason": null,
  "last_move": null,
  "move_count": 0
}
```

Board values: `0` = empty, `1` = black, `2` = white

## Server Options

```bash
python scripts/othello_server.py [options]
```

| Flag | Default | Description |
|------|---------|-------------|
| `--port` | `3119` | Server port |
| `--human-color` | `black` | Human player color (`black` or `white`) |
| `--no-browser` | off | Don't auto-open the browser |

## Security

- The server binds to `127.0.0.1` only (localhost) — no external network access
- No dependencies beyond the Python standard library
- No data is sent to external services

## Trigger Phrases

This skill activates when you say things like:
- "Let's play Othello"
- "Play Reversi"
- "I want to play a board game"
- "Play against Claude"

## License

Apache License 2.0 — see [LICENSE.txt](LICENSE.txt) for details.
