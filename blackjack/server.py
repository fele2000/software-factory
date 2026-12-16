"""Local blackjack server. Run from the repo root: python -m blackjack.server"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from blackjack.cards import hand_value
from blackjack.round import Round

PAGE = Path(__file__).with_name("index.html")


def label(card):
    return card.rank + " of " + card.suit


class Game:
    def __init__(self):
        self.round = Round()

    def state(self):
        r = self.round
        over = r.is_over
        player_total = hand_value(r.player)
        if not over:
            outcome = None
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
            "player": [label(c) for c in r.player],
            "player_total": player_total,
            "dealer": dealer,
            "dealer_total": hand_value(r.dealer) if over else None,
            "over": over,
            "outcome": outcome,
        }

    def act(self, action):
        if action == "new":
            self.round = Round()
        elif not self.round.is_over:
            if action == "hit":
                self.round.hit()
            elif action == "stand":
                self.round.stand()
        return self.state()


game = Game()


class Handler(BaseHTTPRequestHandler):
    def _send(self, body, ctype):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data):
        self._send(json.dumps(data).encode(), "application/json")

    def do_GET(self):
        if self.path == "/":
            self._send(PAGE.read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/state":
            self._json(game.state())
        else:
            self.send_error(404)

    def do_POST(self):
        action = self.path.lstrip("/")
        if action in ("hit", "stand", "new"):
            self._json(game.act(action))
        else:
            self.send_error(404)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    server = HTTPServer(("127.0.0.1", 8000), Handler)
    print("Blackjack running at http://127.0.0.1:8000/")
    server.serve_forever()
