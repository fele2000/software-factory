"""Tests for Split (rules, chips and server)."""
import json
import threading
from http.server import HTTPServer

import pytest

import blackjack.web.server as srv
from blackjack.rules.game import Game
from blackjack.tests.helpers import fixed_deck as deck_of
from blackjack.tests.test_server import call, call_err, deal


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(srv, "game", srv.Table())
    s = HTTPServer(("127.0.0.1", 0), srv.Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_address[1]
    s.shutdown()


def new(player, dealer, *rest, bet=50, balance=1000):
    g = Game()
    g.balance = balance
    g.start_round(bet, deck_of(player, dealer, *rest))
    return g


# can_split

@pytest.mark.parametrize("pair,ok", [(["8", "8"], True), (["K", "Q"], False), (["K", "K"], True),
                                     (["8", "9"], False)])
def test_can_split_by_rank(pair, ok):
    g = new(pair, ["10", "7"])
    assert g.can_split is ok and g.round.can_split is ok


def test_can_split_needs_balance():
    assert not new(["8", "8"], ["10", "7"], bet=50, balance=99).can_split
    assert new(["8", "8"], ["10", "7"], bet=50, balance=100).can_split


def test_cannot_split_after_hit_or_twice():
    g = new(["8", "8"], ["10", "7"], "2", "3", "4")  # dealt: 8,8 vs 10,7; then draws 2 (hit)
    g.hit()
    assert not g.can_split
    with pytest.raises(ValueError):
        g.split()
    g = new(["8", "8"], ["10", "7"], "8", "3", "4")
    g.split()
    assert not g.can_split  # once per round, even with another pair


def test_split_rejected_changes_nothing():
    g = new(["8", "9"], ["10", "7"])
    with pytest.raises(ValueError):
        g.split()
    assert g.balance == 950 and g.bet == 50 and len(g.round.player) == 2


def test_split_too_few_chips_raises_and_changes_nothing():
    g = new(["8", "8"], ["10", "7"], "3", "4", bet=50, balance=99)  # 49 left, bet 50
    assert not g.can_split
    with pytest.raises(ValueError, match="Not enough chips"):
        g.split()
    assert g.balance == 49 and g.bet == 50 and g.hand_bets == [0, 0]
    assert not g.round.is_split and len(g.round.player) == 2 and not g.round.is_over


# the split itself

def test_split_two_hands_and_bets():
    g = new(["8", "8"], ["10", "7"], "3", "4")
    g.split()
    r = g.round
    assert [[c.rank for c in h] for h in r.hands] == [["8", "3"], ["8", "4"]]
    assert g.hand_bets == [50, 50] and g.bet == 100 and g.balance == 900
    assert r.active == 0 and not r.is_over


def test_play_first_then_second_then_dealer():
    g = new(["8", "8"], ["10", "6"], "3", "4", "10", "5", "9")
    g.split()
    g.hit()  # hand 1: 8+3+10 = 21
    assert g.round.active == 0
    g.stand()
    assert g.round.active == 1 and not g.round.is_over
    assert len(g.round.dealer) == 2
    g.stand()  # hand 2: 12; dealer 16 draws 5 -> 21
    assert g.round.is_over and len(g.round.dealer) == 3
    # hand 1: 21 vs dealer 21 = push (+50), hand 2: 12 loses
    assert g.balance == 950


def test_bust_first_hand_moves_to_second():
    g = new(["8", "8"], ["10", "7"], "3", "4", "K", "9")
    g.split()
    g.hit()  # 8+3+K = 21
    g.hit()  # 21 + 9 = 30, bust
    assert g.round.active == 1 and g.round.hand_results == [None, None]


def test_double_on_split_hand():
    g = new(["8", "8"], ["10", "7"], "3", "4", "10", "10")
    g.split()
    assert g.can_double
    g.double()  # hand 1: 8+3+10 = 21, bet 100
    assert g.hand_bets == [100, 50] and g.bet == 150 and g.balance == 850
    assert g.round.active == 1 and g.can_double
    g.stand()  # hand 2: 12 vs dealer 17
    assert g.round.hand_results == ["player win", "dealer win"]
    assert g.balance == 850 + 200 and g.bet == 0


def test_double_on_split_hand_needs_chips():
    g = new(["8", "8"], ["10", "7"], "3", "4", bet=50, balance=100)
    g.split()
    assert g.balance == 0 and not g.can_double
    with pytest.raises(ValueError):
        g.double()
    assert g.hand_bets == [50, 50]


def test_not_game_over_with_zero_balance_during_split():
    g = new(["8", "8"], ["10", "7"], "3", "4", bet=50, balance=100)
    g.split()
    assert g.balance == 0 and not g.is_over


# split aces

def test_split_aces_one_card_each_then_finished():
    g = new(["A", "A"], ["10", "7"], "K", "5")
    g.split()
    r = g.round
    assert r.is_over and [len(h) for h in r.hands] == [2, 2]
    # A+K = 21 pays 1:1 (not 3:2); A+5 = 16 loses to 17
    assert r.hand_results == ["player win", "dealer win"]
    assert g.balance == 900 + 100
    with pytest.raises(ValueError):
        g.double()
    with pytest.raises(ValueError):
        g.split()


def test_split_aces_dealer_still_plays():
    g = new(["A", "A"], ["10", "6"], "9", "9", "5")
    g.split()
    assert len(g.round.dealer) == 3  # 16 draws a 5


# dealer play and settlement

OUTCOMES = {  # hand total vs dealer total -> result
    "win": "player win", "lose": "dealer win", "push": "push", "bust": "dealer win",
}


def play(a, b):
    # Dealer 10+7 = 17 and never draws. Hands are 8+x: win 18, push 17, lose 10, bust 13 then a K.
    # Deck: first hand card, second hand card, then the K for each hand that hits.
    first = {"win": "10", "lose": "2", "push": "9", "bust": "5"}
    rest = ["K" for k in (a, b) if k == "bust"]
    g = new(["8", "8"], ["10", "7"], first[a], first[b], *rest, bet=10)
    g.split()
    for kind in (a, b):
        if kind == "bust":
            g.hit()
        else:
            g.stand()
    return g


EXPECTED = {"win": 10, "lose": -10, "push": 0, "bust": -10}


@pytest.mark.parametrize("a", ["win", "lose", "push", "bust"])
@pytest.mark.parametrize("b", ["win", "lose", "push", "bust"])
def test_mixed_results(a, b):
    g = play(a, b)
    assert g.round.is_over
    assert g.balance - 1000 == EXPECTED[a] + EXPECTED[b]
    assert g.round.hand_results[0] == OUTCOMES[a] and g.round.hand_results[1] == OUTCOMES[b]
    assert len(g.round.dealer) == 2  # dealer 17 never draws here


@pytest.mark.parametrize("a", ["win", "lose", "push", "bust"])
def test_double_one_hand_with_each_result(a):
    # Hand 1 doubles. Dealer 10+7 = 17. Hand 1 = 8 + x, then one doubled card.
    cards = {"win": ["2", "8"], "lose": ["2", "2"], "push": ["2", "7"], "bust": ["5", "K"]}
    x, extra = cards[a]
    g = new(["8", "8"], ["10", "7"], x, "10", extra, bet=10)  # hand 2: 8+10 = 18 stands
    g.split()
    g.double()
    g.stand()
    assert g.round.is_over
    assert g.round.hand_results[0] == OUTCOMES[a]
    assert g.balance - 1000 == 2 * EXPECTED[a] + 10  # hand 2 wins 10 against 17


def test_both_bust_dealer_draws_nothing():
    g = new(["8", "8"], ["10", "6"], "5", "5", "K", "K", bet=10)
    g.split()
    g.hit()
    g.hit()
    assert g.round.is_over and len(g.round.dealer) == 2
    assert g.balance == 980


def test_one_bust_dealer_plays_for_other():
    g = new(["8", "8"], ["10", "6"], "5", "10", "K", "5", bet=10)
    g.split()
    g.hit()  # bust
    g.stand()  # 18; dealer 16 draws 5 -> 21
    assert len(g.round.dealer) == 3
    assert g.round.hand_results == ["dealer win", "dealer win"]


def test_split_21_pays_even_money():
    g = new(["A", "A"], ["10", "7"], "K", "K", bet=10)  # both A+K = 21 after split aces
    g.split()
    assert g.round.hand_results == ["player win", "player win"]
    assert g.balance == 1000 - 20 + 40  # 1:1, not 3:2


# server

def state(port):
    return json.loads(call(port, "/state"))


def start(monkeypatch, player, dealer, *rest, bet=50):
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(player, dealer, *rest))


def test_server_can_split_flag(server, monkeypatch):
    start(monkeypatch, ["8", "8"], ["10", "7"], "3", "4")
    st = json.loads(deal(server, 50))
    assert st["can_split"] is True and st["split"] is False and st["hands"] == []


def test_server_can_split_false_for_k_q(server, monkeypatch):
    start(monkeypatch, ["K", "Q"], ["10", "7"])
    assert json.loads(deal(server, 50))["can_split"] is False


def test_server_split_flow_hides_hole_card(server, monkeypatch):
    start(monkeypatch, ["8", "8"], ["10", "6"], "3", "4", "10", "5")
    deal(server, 50)
    st = json.loads(call(server, "/split", "POST"))
    assert st["split"] and st["balance"] == 900 and st["bet"] == 100
    assert len(st["hands"]) == 2 and [h["bet"] for h in st["hands"]] == [50, 50]
    assert [h["active"] for h in st["hands"]] == [True, False]
    assert st["dealer"][1] is None and st["dealer_total"] is None and not st["can_split"]
    st = json.loads(call(server, "/stand", "POST"))
    assert [h["active"] for h in st["hands"]] == [False, True]
    assert st["dealer"][1] is None  # still hidden while the second hand plays
    st = json.loads(call(server, "/stand", "POST"))
    # dealer 10+6 draws a 10 and busts: both hands win
    assert st["over"] and None not in st["dealer"] and st["dealer_total"] == 26
    assert [h["result"] for h in st["hands"]] == ["player win", "player win"]
    assert st["balance"] == 1100 and st["chips_change"] == 100


def test_server_rejects_bad_split_and_changes_nothing(server, monkeypatch):
    start(monkeypatch, ["K", "Q"], ["10", "7"])
    before = deal(server, 50)
    status, err = call_err(server, "/split")
    assert status == 400 and "Split" in err["error"]
    assert state(server) == json.loads(before)


def test_server_rejects_split_with_too_few_chips(server, monkeypatch):
    start(monkeypatch, ["8", "8"], ["10", "7"], "3", "4")
    before = deal(server, 600)  # 400 chips left, a second bet of 600 is not covered
    assert json.loads(before)["can_split"] is False
    status, err = call_err(server, "/split")
    assert status == 400 and "chips" in err["error"]
    assert state(server) == json.loads(before)


def test_server_split_needs_a_round(server):
    assert call_err(server, "/split")[0] == 400


def test_server_rejects_double_when_not_allowed_on_split_hand(server, monkeypatch):
    start(monkeypatch, ["8", "8"], ["10", "7"], "3", "4", "2")
    deal(server, 50)
    call(server, "/split", "POST")
    call(server, "/hit", "POST")
    before = state(server)
    assert call_err(server, "/double")[0] == 400
    assert state(server) == before
