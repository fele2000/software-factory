import json
import random
import re
import threading
import urllib.error
import urllib.request
from http.server import HTTPServer
from pathlib import Path

import pytest

import blackjack.web.server as srv
from blackjack.rules.cards import Card, Deck
from blackjack.tests.helpers import fixed_deck


def call(port, path, method="GET", body=None):
    data = b"" if method == "POST" else None
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), method=method, data=data)
    with urllib.request.urlopen(req) as r:
        return r.read().decode()


def call_err(port, path, body=None):
    """POST that must be rejected: returns (status, parsed JSON)."""
    try:
        call(port, path, "POST", body)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())
    raise AssertionError("request was not rejected")


def deal(port, bet=5):
    return call(port, "/deal", "POST", {"bet": bet})


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(srv, "game", srv.Table())  # fresh game for every test
    s = HTTPServer(("127.0.0.1", 0), srv.Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_address[1]
    s.shutdown()


def test_flow(server):
    port = server
    random.seed(12345)  # fixed seed: the same deals on every run
    for _ in range(40):
        if json.loads(call(port, "/state"))["game_over"]:
            call(port, "/restart", "POST")
        raw = deal(port)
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
    monkeypatch.setattr(srv, "deck_factory", lambda: fixed_deck(["10", "6"], ["9", "7"], "2", "K"))
    raw = deal(port)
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
    monkeypatch.setattr(srv, "deck_factory", lambda: fixed_deck(player, dealer, "5"))
    st = json.loads(deal(port))
    assert st["over"] and st["outcome"] == outcome
    assert None not in st["dealer"] and st["dealer_total"] is not None
    assert json.loads(call(port, "/state")) == st
    assert json.loads(call(port, "/hit", "POST")) == st  # no change once over


def test_page_has_no_external_resources_or_rules():
    html = (Path(srv.__file__).parent / "static" / "index.html").read_text()
    assert not re.search(r"(src|href)\s*=\s*[\"']https?:", html)
    assert "21" not in html and "17" not in html


def test_new_game_has_1000_chips_and_no_bet(server):
    st = json.loads(call(server, "/state"))
    assert st["balance"] == 1000 and st["bet"] == 0
    assert not st["game_over"] and not st["active"]


def test_deal_plays_round_and_reports_chips(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: fixed_deck(["10", "6"], ["9", "7"], "2", "K"))
    st = json.loads(deal(port, 100))
    assert st["balance"] == 900 and st["bet"] == 100 and st["active"] and st["chips_change"] is None
    call(port, "/hit", "POST")  # player draws 2 -> 18
    st = json.loads(call(port, "/stand", "POST"))  # dealer 16 draws K and busts
    assert st["over"] and st["outcome"] == "player win"
    assert st["balance"] == 1100 and st["chips_change"] == 100 and st["bet"] == 0


def test_chips_lost_is_negative(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: fixed_deck(["10", "6"], ["9", "9"], "K"))
    deal(port, 25)
    st = json.loads(call(port, "/hit", "POST"))
    assert st["outcome"] == "player bust" and st["chips_change"] == -25
    assert st["balance"] == 975 and st["bet"] == 0


@pytest.mark.parametrize("bet", [0, -5, 1001, 2.5, "50", "abc", None, True, [5]])
def test_rejected_bet_returns_game_message(server, bet):
    port = server
    status, body = call_err(port, "/deal", {"bet": bet})
    assert status == 400
    assert body["error"] == "Bet must be a whole number from 1 to 1000"
    assert json.loads(call(port, "/state"))["balance"] == 1000


@pytest.mark.parametrize("body", [None, b"", b"{}", b"not json", b"[1, 2]", b"\xff\xfe", b'"bet"', b"null"])
def test_bad_requests_rejected_and_server_survives(server, body):
    port = server
    status, err = call_err(port, "/deal", body)
    assert status == 400 and err["error"]
    st = json.loads(call(port, "/state"))
    assert st["balance"] == 1000 and st["bet"] == 0 and not st["active"]


def test_missing_bet_message(server):
    assert call_err(server, "/deal", {})[1]["error"] == "Missing bet"


def test_deal_during_round_rejected(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: fixed_deck(["10", "6"], ["9", "7"], "2", "K"))
    deal(port, 100)
    status, err = call_err(port, "/deal", {"bet": 5})
    assert status == 400 and "in progress" in err["error"]
    assert json.loads(call(port, "/state"))["balance"] == 900


def test_hit_before_any_deal_is_rejected(server):
    assert call_err(server, "/hit")[0] == 400


def test_restart_rejected_unless_game_over(server):
    status, err = call_err(server, "/restart")
    assert status == 400 and err["error"]
    assert json.loads(call(server, "/state"))["balance"] == 1000


def test_game_over_and_restart(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: fixed_deck(["10", "6"], ["9", "9"], "K"))
    deal(port, 1000)
    st = json.loads(call(port, "/hit", "POST"))
    assert st["balance"] == 0 and st["game_over"] and st["chips_change"] == -1000
    assert call_err(port, "/deal", {"bet": 5})[1]["error"] == "The game is over"
    st = json.loads(call(port, "/restart", "POST"))
    assert st["balance"] == 1000 and st["bet"] == 0 and not st["game_over"]


def test_hit_to_exactly_21_is_not_bust(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: fixed_deck(["5", "6"], ["9", "7"], "10"))
    deal(port, 5)
    st = json.loads(call(port, "/hit", "POST"))
    assert st["player_total"] == 21
    assert st["outcome"] != "player bust" and not st["over"]
    assert srv.game.round.result is None  # Game does not mark the hand bust


def test_hidden_card_never_sent_during_round(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: fixed_deck(["10", "6"], ["9", "7"], "2", "K"))
    raw = deal(port, 5)
    assert "7 of spades" not in raw and "7 of spades" not in call(port, "/state")


def test_state_reports_current_sha_or_none_when_unknown(server):
    sha = json.loads(call(server, "/state"))["current_sha"]
    assert sha is None or re.fullmatch(r"[0-9a-f]{40}", sha)


def test_state_reports_the_patched_current_sha(server, monkeypatch):
    monkeypatch.setattr(srv, "CURRENT_SHA", "deadbeef")
    assert json.loads(call(server, "/state"))["current_sha"] == "deadbeef"


def test_current_sha_returns_none_when_git_is_unavailable(monkeypatch):
    def boom(*args, **kwargs):
        raise OSError("git not found")
    monkeypatch.setattr(srv.subprocess, "run", boom)
    assert srv.current_sha() is None
