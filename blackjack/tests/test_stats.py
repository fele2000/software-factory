"""Tests for session statistics: rounds won, lost, pushed, and the biggest win."""
import json
import threading
from http.server import HTTPServer

import pytest

import blackjack.web.server as srv
from blackjack.tests.helpers import fixed_deck as deck_of
from blackjack.tests.test_server import call, deal


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(srv, "game", srv.Table())
    s = HTTPServer(("127.0.0.1", 0), srv.Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_address[1]
    s.shutdown()


def state(port):
    return json.loads(call(port, "/state"))


def test_new_game_has_zero_stats(server):
    assert state(server)["stats"] == {"won": 0, "lost": 0, "pushed": 0, "biggest_win": 0}


def test_win_increments_won_and_biggest_win(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["10", "6"], ["9", "7"], "2", "K"))
    deal(port, 100)
    call(port, "/hit", "POST")
    st = json.loads(call(port, "/stand", "POST"))  # dealer busts: player win, net +100
    assert st["stats"] == {"won": 1, "lost": 0, "pushed": 0, "biggest_win": 100}


def test_loss_increments_lost_and_leaves_biggest_win_at_zero(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["10", "6"], ["9", "9"], "K"))
    deal(port, 25)
    st = json.loads(call(port, "/hit", "POST"))  # player busts
    assert st["outcome"] == "player bust"
    assert st["stats"] == {"won": 0, "lost": 1, "pushed": 0, "biggest_win": 0}


def test_push_increments_pushed(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["A", "K"], ["A", "Q"]))
    st = json.loads(deal(port, 10))
    assert st["outcome"] == "push"
    assert st["stats"] == {"won": 0, "lost": 0, "pushed": 1, "biggest_win": 0}


def test_natural_blackjack_win_on_deal_counts_as_won(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["A", "K"], ["9", "7"]))
    st = json.loads(deal(port, 10))
    assert st["outcome"] == "player win"
    assert st["stats"]["won"] == 1 and st["stats"]["biggest_win"] == 15  # 3:2 payout


def test_stats_accumulate_across_rounds_and_keep_the_largest_win(server, monkeypatch):
    port = server
    # round 1: win 100
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["10", "6"], ["9", "7"], "2", "K"))
    deal(port, 100)
    call(port, "/hit", "POST")
    call(port, "/stand", "POST")
    # round 2: smaller win of 10, should not override the biggest win
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["10", "6"], ["9", "7"], "2", "K"))
    deal(port, 10)
    call(port, "/hit", "POST")
    st = json.loads(call(port, "/stand", "POST"))
    # round 3: a loss
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["10", "6"], ["9", "9"], "K"))
    deal(port, 25)
    st = json.loads(call(port, "/hit", "POST"))
    assert st["stats"] == {"won": 2, "lost": 1, "pushed": 0, "biggest_win": 100}


def test_double_win_counts_the_doubled_net_amount(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["5", "6"], ["10", "7"], "10"))
    deal(port, 50)
    st = json.loads(call(port, "/double", "POST"))
    assert st["chips_change"] == 100
    assert st["stats"] == {"won": 1, "lost": 0, "pushed": 0, "biggest_win": 100}


def test_split_counts_each_hand_separately(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["8", "8"], ["10", "6"], "3", "4", "10", "5"))
    deal(port, 50)
    call(port, "/split", "POST")
    call(port, "/stand", "POST")
    st = json.loads(call(port, "/stand", "POST"))  # dealer busts: both hands win
    assert st["stats"] == {"won": 2, "lost": 0, "pushed": 0, "biggest_win": 100}


def test_split_mixed_results_counted_per_hand_but_net_for_biggest_win(server, monkeypatch):
    port = server
    # hand 1 (8+10=18) beats dealer 17; hand 2 (8+2=10) loses to dealer 17.
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["8", "8"], ["10", "7"], "10", "2"))
    deal(port, 50)
    call(port, "/split", "POST")
    call(port, "/stand", "POST")
    st = json.loads(call(port, "/stand", "POST"))
    assert st["stats"]["won"] == 1 and st["stats"]["lost"] == 1
    assert st["stats"]["biggest_win"] == 0  # net for the round is 0 (+50 - 50)


def test_restart_resets_stats(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["10", "6"], ["9", "9"], "K"))
    deal(port, 1000)
    call(port, "/hit", "POST")
    st = state(port)
    assert st["game_over"] and st["stats"]["lost"] == 1
    st = json.loads(call(port, "/restart", "POST"))
    assert st["stats"] == {"won": 0, "lost": 0, "pushed": 0, "biggest_win": 0}


def test_repeated_state_calls_do_not_double_count(server, monkeypatch):
    port = server
    monkeypatch.setattr(srv, "deck_factory", lambda: deck_of(["10", "6"], ["9", "7"], "2", "K"))
    deal(port, 100)
    call(port, "/hit", "POST")
    call(port, "/stand", "POST")
    st1 = state(port)
    st2 = state(port)
    assert st1["stats"] == st2["stats"] == {"won": 1, "lost": 0, "pushed": 0, "biggest_win": 100}


def test_page_shows_a_labeled_statistics_section():
    html = srv.PAGE.read_text(encoding="utf-8")
    js = srv.SCRIPT.read_text(encoding="utf-8")
    assert "Statistics" in html
    for stat_id in ("stat-won", "stat-lost", "stat-pushed", "stat-biggest-win"):
        assert 'id="%s"' % stat_id in html
        assert stat_id in js
