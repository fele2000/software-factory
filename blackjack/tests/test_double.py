"""Tests for the chip clamp, All-in and Double."""
import json
import threading
from http.server import HTTPServer

import pytest

import blackjack.web.server as srv
from blackjack.rules.game import Game
from blackjack.tests.helpers import fixed_deck as deck_of
from blackjack.tests.test_page import APP_JS, INDEX, node_eval
from blackjack.tests.test_server import call, call_err, deal


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(srv, "game", srv.Table())
    s = HTTPServer(("127.0.0.1", 0), srv.Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_address[1]
    s.shutdown()


# Game

def test_bet_above_balance_rejected_nothing_changes():
    g = Game()
    g.balance = 87
    with pytest.raises(ValueError):
        g.start_round(100, deck_of(["10", "8"], ["10", "7"]))
    assert g.balance == 87 and g.bet == 0 and g.round is None


def test_can_double_cases():
    g = Game()
    assert not g.can_double  # before the deal
    g.start_round(50, deck_of(["2", "3"], ["10", "7"], "4"))
    assert g.can_double
    g.hit()
    assert not g.can_double  # three cards
    g2 = Game()
    g2.balance = 60
    g2.start_round(50, deck_of(["2", "3"], ["10", "7"]))
    assert not g2.can_double  # 10 left, bet 50
    g3 = Game()
    g3.balance = 100
    g3.start_round(50, deck_of(["2", "3"], ["10", "7"]))
    assert g3.can_double  # remaining balance exactly the bet


def test_double_win_pays_on_doubled_bet():
    g = Game()
    g.start_round(50, deck_of(["5", "6"], ["10", "7"], "10"))
    g.double()
    assert len(g.round.player) == 3 and g.round.is_over
    assert g.balance == 1100 and g.bet == 0 and not g.can_double


def test_double_loss():
    g = Game()
    g.start_round(50, deck_of(["5", "6"], ["10", "9"], "2"))
    g.double()
    assert g.balance == 900


def test_double_bust_ends_round_dealer_does_not_play():
    g = Game()
    g.start_round(50, deck_of(["10", "6"], ["2", "3"], "K"))
    g.double()
    assert g.balance == 900 and len(g.round.dealer) == 2


def test_double_with_balance_equal_to_bet_allowed():
    g = Game()
    g.balance = 100
    g.start_round(50, deck_of(["5", "6"], ["10", "7"], "10"))
    g.double()
    assert g.balance == 200


def test_double_rejected_when_not_allowed_nothing_changes():
    g = Game()
    with pytest.raises(ValueError):
        g.double()
    g.start_round(50, deck_of(["2", "3"], ["10", "7"], "4"))
    g.hit()
    snap = (g.balance, g.bet, len(g.round.player))
    with pytest.raises(ValueError):
        g.double()
    assert (g.balance, g.bet, len(g.round.player)) == snap
    g2 = Game()
    g2.balance = 60
    g2.start_round(50, deck_of(["2", "3"], ["10", "7"]))
    with pytest.raises(ValueError):
        g2.double()
    assert (g2.balance, g2.bet) == (10, 50)


# Server

def test_can_double_flag_and_double_endpoint(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["5", "6"], ["10", "7"], "10"))
    assert json.loads(call(port, "/state"))["can_double"] is False
    s = json.loads(deal(port, 50))
    assert s["can_double"] is True
    s = json.loads(call(port, "/double", "POST"))
    assert s["over"] and s["chips_change"] == 100 and s["can_double"] is False and s["balance"] == 1100
    status, body = call_err(port, "/double")
    assert status == 400 and body["error"]


def test_losing_double_chips_change(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["5", "6"], ["10", "9"], "2"))
    deal(port, 50)
    s = json.loads(call(port, "/double", "POST"))
    assert s["chips_change"] == -100


def test_double_rejected_after_hit_and_bet_over_balance(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["2", "3"], ["10", "7"], "4", "2"))
    deal(port, 50)
    s = json.loads(call(port, "/hit", "POST"))
    assert s["can_double"] is False
    status, body = call_err(port, "/double")
    assert status == 400 and json.loads(call(port, "/state"))["bet"] == 50
    call(port, "/stand", "POST")
    before = json.loads(call(port, "/state"))["balance"]
    status, _ = call_err(port, "/deal", {"bet": before + 1})
    assert status == 400 and json.loads(call(port, "/state"))["balance"] == before


# Page

def test_chip_click_is_clamped_to_total_bet():
    r = node_eval("[a.addChip(0,100,87),a.addChip(50,50,87),a.addChip(0,25,87),a.addChip(87,5,87)]")
    assert r == [87, 87, 25, 87]


def test_page_has_allin_and_double_buttons_driven_by_server():
    html = INDEX.read_text(encoding="utf-8")
    js = APP_JS.read_text(encoding="utf-8")
    assert 'id="allin"' in html and 'id="double"' in html
    assert '$("double").disabled = !s.can_double' in js
    assert '$("allin").onclick = function () { pending = balance;' in js
    assert '$("allin").disabled = s.active || s.game_over' in js
