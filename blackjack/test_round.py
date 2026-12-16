import pytest
from blackjack.cards import Card, Deck, hand_value
from blackjack.round import Round, PLAYER_WIN, DEALER_WIN, PUSH


def make_round(player, dealer, *rest):
    """Known deck. Deal order: player, dealer, player, dealer, then rest."""
    order = [player[0], dealer[0], player[1], dealer[1], *rest]
    deck = Deck()
    deck.cards = [Card(r, "spades") for r in reversed(order)]  # draw() pops from the end
    return Round(deck), deck


def test_initial_deal():
    r, _ = make_round(["2", "5"], ["3", "7"])
    assert [c.rank for c in r.player] == ["2", "5"]
    assert [c.rank for c in r.dealer] == ["3", "7"]


def test_default_deck():
    r = Round()
    assert len(r.player) == 2 and len(r.dealer) == 2 and len(r.deck) == 48


def test_hit_adds_one_card():
    r, _ = make_round(["2", "5"], ["3", "7"], "4")
    r.hit()
    assert len(r.player) == 3 and len(r.dealer) == 2 and not r.is_over


def test_player_bust_ends_round_dealer_does_not_draw():
    r, deck = make_round(["10", "6"], ["2", "3"], "K", "9")
    assert r.hit() == DEALER_WIN
    assert r.is_over and len(r.dealer) == 2 and len(deck) == 1


def test_ace_prevents_bust():
    r, _ = make_round(["A", "5"], ["2", "3"], "K")
    r.hit()
    assert not r.is_over and hand_value(r.player) == 16


def test_dealer_stops_on_soft_17():
    r, deck = make_round(["10", "8"], ["A", "6"], "5")
    assert r.stand() == PLAYER_WIN  # 18 vs soft 17
    assert len(r.dealer) == 2 and len(deck) == 1


def test_dealer_draws_until_17_then_stops():
    r, deck = make_round(["10", "8"], ["2", "3"], "4", "8", "K")
    assert r.stand() == PLAYER_WIN  # dealer 2+3+4+8 = 17, stops; player 18
    assert len(r.dealer) == 4 and len(deck) == 1


def test_player_win_higher_total():
    r, _ = make_round(["10", "9"], ["10", "8"])
    assert r.stand() == PLAYER_WIN


def test_player_win_dealer_bust():
    r, _ = make_round(["10", "2"], ["10", "6"], "K")
    assert r.stand() == PLAYER_WIN


def test_dealer_win():
    r, _ = make_round(["10", "7"], ["10", "9"])
    assert r.stand() == DEALER_WIN


def test_push():
    r, _ = make_round(["10", "8"], ["9", "9"])
    assert r.stand() == PUSH


def test_natural_ends_round_at_once():
    r, _ = make_round(["A", "K"], ["7", "7"], "7")
    assert r.is_over and r.result == PLAYER_WIN
    r, _ = make_round(["7", "7"], ["A", "K"])
    assert r.result == DEALER_WIN
    r, _ = make_round(["A", "K"], ["A", "Q"])
    assert r.result == PUSH


def test_hand_values():
    assert hand_value([Card("A", "spades"), Card("K", "spades"), Card("5", "spades")]) == 16
    assert hand_value([Card("A", "spades"), Card("K", "spades")]) == 21


def test_actions_after_round_end_raise():
    r, _ = make_round(["10", "8"], ["9", "9"], "5")
    r.stand()
    with pytest.raises(ValueError, match="already ended"):
        r.hit()
    with pytest.raises(ValueError, match="already ended"):
        r.stand()


def test_actions_after_bust_raise():
    r, _ = make_round(["10", "6"], ["2", "3"], "K")
    r.hit()
    with pytest.raises(ValueError, match="already ended"):
        r.hit()
    with pytest.raises(ValueError, match="already ended"):
        r.stand()
