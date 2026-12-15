from blackjack.cards import Deck, hand_value

PLAYER_WIN = "player win"
DEALER_WIN = "dealer win"
PUSH = "push"


class Round:
    """One round of blackjack. Pass a Deck to control card order (cards are drawn with deck.draw())."""

    def __init__(self, deck=None):
        if deck is None:
            deck = Deck()
            deck.shuffle()
        self.deck = deck
        self.player = []
        self.dealer = []
        for _ in range(2):
            self.player.append(deck.draw())
            self.dealer.append(deck.draw())
        self.result = None

    @property
    def is_over(self):
        return self.result is not None

    def _check_active(self):
        if self.is_over:
            raise ValueError("The round has already ended")

    def hit(self):
        self._check_active()
        self.player.append(self.deck.draw())
        if hand_value(self.player) > 21:
            self.result = DEALER_WIN
        return self.result

    def stand(self):
        self._check_active()
        while hand_value(self.dealer) < 17:
            self.dealer.append(self.deck.draw())
        p, d = hand_value(self.player), hand_value(self.dealer)
        if d > 21 or p > d:
            self.result = PLAYER_WIN
        elif p < d:
            self.result = DEALER_WIN
        else:
            self.result = PUSH
        return self.result
