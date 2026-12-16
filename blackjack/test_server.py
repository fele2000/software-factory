import json
import random
import re
import threading
import urllib.request
from http.server import HTTPServer
from pathlib import Path

import pytest

import blackjack.server as srv
from blackjack.cards import Card, Deck
from blackjack.round import Round


def call(port, path, method="GET"):
    data = b"" if method == "POST" else None
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), method=method, data=data)
    with urllib.request.urlopen(req) as r:
        return r.read().decode()


def fixed_deck(player, dealer, *rest):
    """Known deck. Deal order: player, dealer, player, dealer, then rest."""
    order = [player[0], dealer[0], player[1], dealer[1], *rest]
    deck = Deck()
    deck.cards = [Card(r, "spades") for r in reversed(order)]  # draw() pops from the end
    return deck


@pytest.fixture
def server():
    s = HTTPServer(("127.0.0.1", 0), srv.Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_address[1]
    s.shutdown()


def test_flow(server):
    port = server
    random.seed(12345)  # fixed seed: the same deals on every run
    for _ in range(40):
        raw = call(port, "/new", "POST")
        st = json.loads(raw)
        assert len(st["player"]) == 2
        if st["over"]:
            # Outdated rule (before #5): a new round was assumed never over after the deal.
            # Now a two-card 21 ends it at once, with the dealer revealed.
            assert st["outcome"] in ("player win", "dealer win", "push")
            assert None not in st["dealer"] and st["dealer_total"] is not None
            assert 21 in (st["player_total"], st["dealer_total"])
            assert json.loads(call(port, "/hit", "POST")) == st
            continue
        assert st["outcome"] is None
        assert st["dealer"][1] is None and st["dealer_total"] is None
        hidden = srv.label(srv.game.round.dealer[1])
        assert hidden not in raw and hidden not in call(port, "/state")
        st = json.loads(call(port, "/hit", "POST"))
        if st["over"]:
            assert st["outcome"] == "player bust" and None not in st["dealer"]
        else:
            assert len(st["player"]) == 3 and st["dealer"][1] is None
            st = json.loads(call(port, "/stand", "POST"))
            assert st["over"] and None not in st["dealer"]
            assert st["outcome"] in ("player win", "dealer win", "push")
        assert json.loads(call(port, "/hit", "POST")) == st  # no change once over


def test_flow_known_deck_no_21(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "Round", lambda: Round(fixed_deck(["10", "6"], ["9", "7"], "2", "K")))
    raw = call(port, "/new", "POST")
    st = json.loads(raw)
    assert not st["over"] and st["outcome"] is None
    assert st["dealer"][1] is None and st["dealer_total"] is None
    hidden = srv.label(srv.game.round.dealer[1])
    assert hidden not in raw and hidden not in call(port, "/state")
    st = json.loads(call(port, "/hit", "POST"))
    assert not st["over"] and len(st["player"]) == 3 and st["dealer"][1] is None
    st = json.loads(call(port, "/stand", "POST"))
    assert st["over"] and None not in st["dealer"]
    assert st["outcome"] == "player win"  # player 18, dealer 16 draws K and busts
    assert json.loads(call(port, "/hit", "POST")) == st


@pytest.mark.parametrize("player,dealer,outcome", [
    (["A", "K"], ["9", "7"], "player win"),
    (["9", "7"], ["A", "K"], "dealer win"),
    (["A", "K"], ["A", "Q"], "push"),
])
def test_two_card_21_ends_round_after_deal(server, monkeypatch, player, dealer, outcome):
    port = server
    monkeypatch.setattr(srv, "Round", lambda: Round(fixed_deck(player, dealer, "5")))
    st = json.loads(call(port, "/new", "POST"))
    assert st["over"] and st["outcome"] == outcome
    assert None not in st["dealer"] and st["dealer_total"] is not None
    assert json.loads(call(port, "/state")) == st
    assert json.loads(call(port, "/hit", "POST")) == st  # no change once over


def test_page_has_no_external_resources_or_rules():
    html = Path(srv.__file__).with_name("index.html").read_text()
    assert not re.search(r"(src|href)\s*=\s*[\"']https?:", html)
    assert "21" not in html and "17" not in html
