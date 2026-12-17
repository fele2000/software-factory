"""Local blackjack server. Run from the repo root: python -m blackjack"""
import json
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from blackjack.rules.cards import hand_value
from blackjack.rules.game import Game as ChipGame
from blackjack.rules.round import PLAYER_WIN, DEALER_WIN, PUSH

PAGE = Path(__file__).parent / "static" / "index.html"
STYLE = Path(__file__).parent / "static" / "style.css"
SCRIPT = Path(__file__).parent / "static" / "app.js"
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BAD_BODY = 'Malformed request: body must be JSON like {"bet": 25}'


def current_sha():
    """Commit SHA this server is running from, or None if it can't be determined."""
    try:
        result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT,
                                 capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


CURRENT_SHA = current_sha()


def label(card):
    return card.rank + " of " + card.suit


def deck_factory():
    """Deck for each new round. None lets Game shuffle a fresh one (tests replace this)."""
    return None


class Table:
    """Wraps the chip Game for the web. All chip and round rules live in blackjack.game."""

    def __init__(self):
        self.game = ChipGame()
        self.balance_before = None  # balance before the bet, for chips won or lost
        self.stats = {"won": 0, "lost": 0, "pushed": 0, "biggest_win": 0}
        self._settled = True  # no round in progress, nothing left to record

    @property
    def round(self):
        return self.game.round

    def _tally(self, result):
        if result == PLAYER_WIN:
            self.stats["won"] += 1
        elif result == DEALER_WIN:
            self.stats["lost"] += 1
        elif result == PUSH:
            self.stats["pushed"] += 1

    def _record_stats_if_over(self):
        """Count a finished round's hands once, and track the biggest net win."""
        r = self.round
        if r is None or not r.is_over or self._settled:
            return
        self._settled = True
        if r.is_split:
            for result in r.hand_results:
                self._tally(result)
        else:
            self._tally(r.result)
        net = self.game.balance - self.balance_before
        if net > self.stats["biggest_win"]:
            self.stats["biggest_win"] = net

    def state(self):
        g = self.game
        r = g.round
        base = {"balance": g.balance, "bet": g.bet, "game_over": g.is_over,
                "active": r is not None and not r.is_over, "can_double": g.can_double,
                "can_split": g.can_split, "split": r is not None and r.is_split, "hands": [],
                "stats": dict(self.stats), "current_sha": CURRENT_SHA}
        if r is None:
            return {**base, "player": [], "player_total": None, "dealer": [], "dealer_total": None,
                    "over": False, "outcome": None, "chips_change": None}
        over = r.is_over
        player_total = hand_value(r.player)
        hands = []
        if r.is_split:
            for i, h in enumerate(r.hands):
                total = hand_value(h)
                result = "player bust" if total > 21 else r.hand_results[i]
                hands.append({"cards": [label(c) for c in h], "total": total, "bet": g.hand_bets[i],
                              "result": result, "active": not over and i == r.active})
            base["hands"] = hands
        if not over:
            outcome = None
        elif r.is_split:
            outcome = "split"
        elif player_total > 21:
            outcome = "player bust"
        else:
            outcome = r.result
        if over:
            dealer = [label(c) for c in r.dealer]
        else:
            # The hidden card is sent as null: no value or identity.
            dealer = [label(r.dealer[0])] + [None] * (len(r.dealer) - 1)
        return {
            **base,
            "player": [label(c) for c in r.player],
            "player_total": player_total,
            "dealer": dealer,
            "dealer_total": hand_value(r.dealer) if over else None,
            "over": over,
            "outcome": outcome,
            "chips_change": g.balance - self.balance_before if over else None,
        }

    def deal(self, bet):
        before = self.game.balance
        self.game.start_round(bet, deck_factory())  # raises ValueError if Game rejects the bet
        self.balance_before = before
        self._settled = False
        self._record_stats_if_over()
        return self.state()

    def act(self, action):
        if self.game.round is None:
            raise ValueError("No round has been dealt yet")
        if action == "double":
            self.game.double()  # raises ValueError with a clear message if not allowed
        elif action == "split":
            self.game.split()
        elif not self.game.round.is_over:
            if action == "hit":
                self.game.hit()
            else:
                self.game.stand()
        self._record_stats_if_over()
        return self.state()

    def restart(self):
        if not self.game.is_over:
            raise ValueError("The game is not over")
        self.game = ChipGame()
        self.balance_before = None
        self.stats = {"won": 0, "lost": 0, "pushed": 0, "biggest_win": 0}
        self._settled = True
        return self.state()


game = Table()


class Handler(BaseHTTPRequestHandler):
    def _send(self, body, ctype, status=200):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status=200):
        self._send(json.dumps(data).encode(), "application/json", status)

    def _error(self, message):
        self._json({"error": message}, 400)

    def do_GET(self):
        if self.path == "/":
            self._send(PAGE.read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/style.css":
            self._send(STYLE.read_bytes(), "text/css; charset=utf-8")
        elif self.path == "/app.js":
            self._send(SCRIPT.read_bytes(), "application/javascript; charset=utf-8")
        elif self.path == "/state":
            self._json(game.state())
        else:
            self.send_error(404)

    def _read_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        return self.rfile.read(length) if length > 0 else b""

    def do_POST(self):
        action = self.path.lstrip("/")
        if action not in ("hit", "stand", "double", "split", "deal", "restart"):
            self.send_error(404)
            return
        raw = self._read_body()
        try:
            if action == "deal":
                try:
                    data = json.loads(raw)
                except (TypeError, ValueError):
                    return self._error(BAD_BODY)
                if not isinstance(data, dict):
                    return self._error(BAD_BODY)
                if "bet" not in data:
                    return self._error("Missing bet")
                self._json(game.deal(data["bet"]))
            elif action == "restart":
                self._json(game.restart())
            else:
                self._json(game.act(action))
        except ValueError as e:
            self._error(str(e))

    def log_message(self, *args):
        pass


def main():
    server = HTTPServer(("127.0.0.1", 8000), Handler)
    print("Blackjack running at http://127.0.0.1:8000/")
    server.serve_forever()
