#!/usr/bin/env python3
"""Othello (Reversi) game server for Claude Code.

Runs a local HTTP server that:
- Serves the browser UI (othello.html)
- Manages game state and enforces Othello rules
- Exposes a JSON API for both browser and Claude Code to interact with

API:
  GET  /           -> HTML page
  GET  /state      -> full board state JSON
  POST /move       -> place a stone {"row": int, "col": int, "player": "black"|"white"}
  GET  /status     -> game status {"game_over": bool, "winner": str, "reason": str}
  POST /shutdown   -> graceful server shutdown
"""

import argparse
import copy
import json
import os
import signal
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler

# ---------------------------------------------------------------------------
# Othello game logic
# ---------------------------------------------------------------------------

DIRECTIONS = [(-1, -1), (-1, 0), (-1, 1),
              (0, -1),          (0, 1),
              (1, -1),  (1, 0), (1, 1)]

EMPTY, BLACK, WHITE = 0, 1, 2


def initial_board():
    board = [[EMPTY] * 8 for _ in range(8)]
    board[3][3] = WHITE
    board[3][4] = BLACK
    board[4][3] = BLACK
    board[4][4] = WHITE
    return board


def opponent(player):
    return WHITE if player == BLACK else BLACK


def in_bounds(r, c):
    return 0 <= r < 8 and 0 <= c < 8


def flips_in_direction(board, r, c, dr, dc, player):
    """Return list of positions that would be flipped in one direction."""
    opp = opponent(player)
    flipped = []
    nr, nc = r + dr, c + dc
    while in_bounds(nr, nc) and board[nr][nc] == opp:
        flipped.append((nr, nc))
        nr += dr
        nc += dc
    if flipped and in_bounds(nr, nc) and board[nr][nc] == player:
        return flipped
    return []


def get_valid_moves(board, player):
    moves = []
    for r in range(8):
        for c in range(8):
            if board[r][c] != EMPTY:
                continue
            for dr, dc in DIRECTIONS:
                if flips_in_direction(board, r, c, dr, dc, player):
                    moves.append((r, c))
                    break
    return moves


def apply_move(board, r, c, player):
    """Apply move and return (new_board, flipped_count). Raises ValueError if invalid."""
    if board[r][c] != EMPTY:
        raise ValueError(f"Cell ({r},{c}) is not empty")
    all_flipped = []
    for dr, dc in DIRECTIONS:
        all_flipped.extend(flips_in_direction(board, r, c, dr, dc, player))
    if not all_flipped:
        raise ValueError(f"No flips for ({r},{c}) — invalid move")
    new_board = copy.deepcopy(board)
    new_board[r][c] = player
    for fr, fc in all_flipped:
        new_board[fr][fc] = player
    return new_board, len(all_flipped)


def count_stones(board):
    black = sum(cell == BLACK for row in board for cell in row)
    white = sum(cell == WHITE for row in board for cell in row)
    return black, white


def check_game_over(board, current_player):
    """Return (game_over, winner_str, reason)."""
    cur_moves = get_valid_moves(board, current_player)
    opp_moves = get_valid_moves(board, opponent(current_player))
    if cur_moves or opp_moves:
        return False, None, None
    # No moves for either player — game over
    b, w = count_stones(board)
    if b > w:
        winner = "black"
    elif w > b:
        winner = "white"
    else:
        winner = "draw"
    return True, winner, f"Black {b} - White {w}"


def player_str(p):
    return "black" if p == BLACK else "white"


def player_from_str(s):
    return BLACK if s == "black" else WHITE


# ---------------------------------------------------------------------------
# Game state (thread-safe)
# ---------------------------------------------------------------------------

class GameState:
    def __init__(self, human_color="black"):
        self.lock = threading.Lock()
        self.board = initial_board()
        self.current_player = BLACK  # Black always goes first
        self.human = player_from_str(human_color)
        self.ai = opponent(self.human)
        self.game_over = False
        self.winner = None
        self.reason = None
        self.last_move = None
        self.move_history = []
        self.pass_count = 0

    def to_dict(self):
        with self.lock:
            b, w = count_stones(self.board)
            valid = get_valid_moves(self.board, self.current_player)
            return {
                "board": self.board,
                "current_player": player_str(self.current_player),
                "human_color": player_str(self.human),
                "ai_color": player_str(self.ai),
                "valid_moves": [{"row": r, "col": c} for r, c in valid],
                "scores": {"black": b, "white": w},
                "game_over": self.game_over,
                "winner": self.winner,
                "reason": self.reason,
                "last_move": self.last_move,
                "move_count": len(self.move_history),
            }

    def make_move(self, row, col, player_s):
        with self.lock:
            if self.game_over:
                return False, "Game is already over"
            player = player_from_str(player_s)
            if player != self.current_player:
                return False, f"Not {player_s}'s turn (current: {player_str(self.current_player)})"
            try:
                self.board, flipped = apply_move(self.board, row, col, player)
            except ValueError as e:
                return False, str(e)
            self.last_move = {"row": row, "col": col, "player": player_s}
            self.move_history.append(self.last_move)
            self.pass_count = 0
            # Advance turn
            self.current_player = opponent(self.current_player)
            # Check if next player must pass
            if not get_valid_moves(self.board, self.current_player):
                opp_moves = get_valid_moves(self.board, opponent(self.current_player))
                if opp_moves:
                    # Current player passes, switch back
                    self.current_player = opponent(self.current_player)
                    self.pass_count += 1
                else:
                    # Neither can move — game over
                    self._finalize()
            # Also check game over
            go, win, reason = check_game_over(self.board, self.current_player)
            if go:
                self._finalize()
            return True, f"Placed at ({row},{col}), flipped {flipped}"

    def _finalize(self):
        self.game_over = True
        b, w = count_stones(self.board)
        if b > w:
            self.winner = "black"
        elif w > b:
            self.winner = "white"
        else:
            self.winner = "draw"
        self.reason = f"Black {b} - White {w}"

    def status_dict(self):
        with self.lock:
            return {
                "game_over": self.game_over,
                "winner": self.winner,
                "reason": self.reason,
                "current_player": player_str(self.current_player),
                "move_count": len(self.move_history),
            }


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------

game_state: GameState = None  # set in main()
html_content: str = ""


class OthelloHandler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        pass  # Suppress request logging

    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self):
        body = html_content.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(length)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        if self.path == "/":
            self._send_html()
        elif self.path == "/state":
            self._send_json(game_state.to_dict())
        elif self.path == "/status":
            self._send_json(game_state.status_dict())
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path == "/move":
            raw = self._read_body()
            try:
                data = json.loads(raw)
                row = int(data["row"])
                col = int(data["col"])
                player = data["player"]
            except (json.JSONDecodeError, KeyError, ValueError) as e:
                self._send_json({"ok": False, "error": f"Bad request: {e}"}, 400)
                return
            ok, msg = game_state.make_move(row, col, player)
            self._send_json({"ok": ok, "message": msg}, 200 if ok else 400)
        elif self.path == "/shutdown":
            self._send_json({"ok": True, "message": "Shutting down"})
            threading.Thread(target=self._shutdown, daemon=True).start()
        else:
            self.send_error(404)

    def _shutdown(self):
        time.sleep(0.3)
        self.server.shutdown()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def kill_port(port):
    """Kill any existing process on the given port (Windows)."""
    import subprocess
    try:
        result = subprocess.run(
            ["netstat", "-ano"], capture_output=True, text=True, timeout=5
        )
        for line in result.stdout.splitlines():
            if f":{port}" in line and "LISTENING" in line:
                parts = line.split()
                pid = parts[-1]
                if pid.isdigit() and int(pid) != os.getpid():
                    subprocess.run(["taskkill", "/F", "/PID", pid],
                                   capture_output=True, timeout=5)
    except Exception:
        pass


def main():
    global game_state, html_content

    parser = argparse.ArgumentParser(description="Othello game server")
    parser.add_argument("--port", type=int, default=3119)
    parser.add_argument("--human-color", choices=["black", "white"], default="black")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    port = args.port
    game_state = GameState(human_color=args.human_color)

    # Load HTML
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    html_path = os.path.join(scripts_dir, "othello.html")
    with open(html_path, "r", encoding="utf-8") as f:
        html_content = f.read()

    # Kill existing process on port
    kill_port(port)
    time.sleep(0.3)

    server = HTTPServer(("127.0.0.1", port), OthelloHandler)
    url = f"http://127.0.0.1:{port}"

    # Write ready file
    ready_path = os.path.join(tempfile.gettempdir(), f"othello_{port}.ready")
    ready_data = {"status": "ready", "port": port, "url": url, "pid": os.getpid(),
                  "human_color": args.human_color}
    with open(ready_path, "w") as f:
        json.dump(ready_data, f)

    print(json.dumps(ready_data), flush=True)

    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()

    def cleanup(signum=None, frame=None):
        try:
            os.remove(ready_path)
        except OSError:
            pass
        sys.exit(0)

    signal.signal(signal.SIGINT, cleanup)
    signal.signal(signal.SIGTERM, cleanup)

    try:
        server.serve_forever()
    finally:
        try:
            os.remove(ready_path)
        except OSError:
            pass


if __name__ == "__main__":
    main()