import random

import pytest
from blackjack.rules.cards import Card, Deck, hand_value, RANKS, SUITS


def hand(*ranks):
    return [Card(r, "spades") for r in ranks]


def test_card_roundtrip():
    c = Card("Q", "hearts")
    assert (c.rank, c.suit) == ("Q", "hearts")


def test_new_deck_has_52_distinct():
    d = Deck()
    assert len(d) == 52
    assert set(d.cards) == {Card(r, s) for r in RANKS for s in SUITS}


def test_shuffle_keeps_cards():
    d = Deck()
    before = set(d.cards)
    d.shuffle()
    assert len(d) == 52 and set(d.cards) == before


def test_shuffle_changes_order():
    random.seed(42)
    d = Deck()
    before = list(d.cards)
    d.shuffle()
    assert d.cards != before


def test_draw_empty_deck_raises():
    d = Deck()
    for _ in range(52):
        d.draw()
    with pytest.raises(ValueError, match="empty deck"):
        d.draw()


def test_draw_removes_card():
    d = Deck()
    c = d.draw()
    assert isinstance(c, Card) and len(d) == 51 and c not in d.cards


@pytest.mark.parametrize("ranks,expected", [
    (["2", "3"], 5), (["K", "Q"], 20), (["A", "9"], 20),
    (["A", "K", "5"], 16), (["A", "A"], 12), ([], 0),
    (["A", "A", "9"], 21), (["A", "A", "K"], 12),
])
def test_hand_value(ranks, expected):
    assert hand_value(hand(*ranks)) == expected


def test_invalid_card():
    with pytest.raises(ValueError):
        Card("1", "hearts")
    with pytest.raises(ValueError):
        Card("2", "stars")
