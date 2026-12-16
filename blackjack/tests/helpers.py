from blackjack.rules.cards import Card, Deck


def fixed_deck(player, dealer, *rest):
    """Known deck. Deal order: player, dealer, player, dealer, then rest."""
    order = [player[0], dealer[0], player[1], dealer[1], *rest]
    deck = Deck()
    deck.cards = [Card(r, "spades") for r in reversed(order)]  # draw() pops from the end
    return deck
