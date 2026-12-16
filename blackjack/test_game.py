import pytest
from blackjack.cards import Card, Deck
from blackjack.game import Game


def deck_of(player, dealer, *rest):
    order = [player[0], dealer[0], player[1], dealer[1], *rest]
    deck = Deck()
    deck.cards = [Card(r, "spades") for r in reversed(order)]
    return deck


def test_starts_with_1000():
    assert Game().balance == 1000


def test_bet_removed_at_round_start():
    g = Game()
    g.start_round(10, deck_of(["10", "8"], ["10", "7"]))
    assert g.balance == 990


@pytest.mark.parametrize("bad", [0, -1, 1001, 1.5, "5", None, True])
def test_bad_bet_rejected(bad):
    g = Game()
    with pytest.raises(ValueError):
        g.start_round(bad)
    assert g.balance == 1000 and g.round is None


def test_max_bet_is_balance():
    g = Game()
    g.start_round(1000, deck_of(["10", "8"], ["10", "7"]))
    assert g.balance == 0


def test_win_pays_1_to_1():
    g = Game()
    g.start_round(10, deck_of(["10", "9"], ["10", "8"]))
    g.stand()
    assert g.balance == 1010


def test_loss():
    g = Game()
    g.start_round(10, deck_of(["10", "7"], ["10", "9"]))
    g.stand()
    assert g.balance == 990


def test_natural_pays_3_to_2_rounded_down():
    g = Game()
    g.start_round(5, deck_of(["A", "K"], ["10", "7"]))
    assert g.round.is_over and g.balance == 1007


def test_natural_beats_three_card_21():
    g = Game()
    g.start_round(10, deck_of(["A", "K"], ["7", "7"], "7"))
    assert g.balance == 1015


def test_dealer_natural_loses_bet():
    g = Game()
    g.start_round(10, deck_of(["10", "7"], ["A", "K"]))
    assert g.round.is_over and g.balance == 990


def test_both_naturals_push():
    g = Game()
    g.start_round(10, deck_of(["A", "K"], ["A", "Q"]))
    assert g.balance == 1000


def test_push_returns_bet():
    g = Game()
    g.start_round(10, deck_of(["10", "8"], ["9", "9"]))
    g.stand()
    assert g.balance == 1000


def test_bust_loses_bet():
    g = Game()
    g.start_round(10, deck_of(["10", "6"], ["2", "3"], "K"))
    g.hit()
    assert g.balance == 990


def test_game_over_at_zero():
    g = Game()
    g.start_round(1000, deck_of(["10", "7"], ["10", "9"]))
    assert not g.is_over  # round still in progress
    g.stand()
    assert g.balance == 0 and g.is_over
    with pytest.raises(ValueError):
        g.start_round(1)


def test_cannot_bet_during_round():
    g = Game()
    g.start_round(10, deck_of(["10", "7"], ["10", "9"]))
    with pytest.raises(ValueError):
        g.start_round(10)
    assert g.balance == 990
