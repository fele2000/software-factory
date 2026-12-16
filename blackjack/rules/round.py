from blackjack.rules.cards import Deck, hand_value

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
        self.hands = None  # after a split: [first_hand, second_hand]
        self.active = 0  # index of the hand being played after a split
        self.finished = [False, False]
        self.doubled = [False, False]
        self.hand_results = [None, None]
        p_nat, d_nat = self.player_natural, self.dealer_natural
        if p_nat and d_nat:
            self.result = PUSH
        elif p_nat:
            self.result = PLAYER_WIN
        elif d_nat:
            self.result = DEALER_WIN

    @property
    def player_natural(self):
        return len(self.player) == 2 and hand_value(self.player) == 21

    @property
    def dealer_natural(self):
        return len(self.dealer) == 2 and hand_value(self.dealer) == 21

    @property
    def is_over(self):
        return self.result is not None

    def _check_active(self):
        if self.is_over:
            raise ValueError("The round has already ended")

    @property
    def is_split(self):
        return self.hands is not None

    @property
    def can_split(self):
        """Rules only: first two cards of the same rank, not yet split, round in play."""
        return (not self.is_over and not self.is_split and len(self.player) == 2
                and self.player[0].rank == self.player[1].rank)

    def split(self):
        if not self.can_split:
            raise ValueError("Split is only allowed on a pair of the same rank, once per round")
        first, second = self.player
        self.hands = [[first, self.deck.draw()], [second, self.deck.draw()]]
        if first.rank == "A":  # split aces: one card each, then both hands are finished
            self.finished = [True, True]
            self.active = 1
            self.player = self.hands[1]
            self._dealer_and_settle()
        else:
            self.active = 0
            self.player = self.hands[0]

    def _finish_hand(self):
        """The active hand is done: move to the second hand, or let the dealer play."""
        self.finished[self.active] = True
        if self.active == 0:
            self.active = 1
            self.player = self.hands[1]
        else:
            self._dealer_and_settle()

    def _dealer_and_settle(self):
        totals = [hand_value(h) for h in self.hands]
        if any(t <= 21 for t in totals):
            while hand_value(self.dealer) < 17:
                self.dealer.append(self.deck.draw())
        d = hand_value(self.dealer)
        for i, t in enumerate(totals):
            if t > 21:
                self.hand_results[i] = DEALER_WIN
            elif d > 21 or t > d:
                self.hand_results[i] = PLAYER_WIN
            elif t < d:
                self.hand_results[i] = DEALER_WIN
            else:
                self.hand_results[i] = PUSH
        self.result = "split"

    def hit(self):
        self._check_active()
        if self.is_split:
            self.player.append(self.deck.draw())
            if hand_value(self.player) > 21:
                self._finish_hand()
            return self.result
        self.player.append(self.deck.draw())
        if hand_value(self.player) > 21:
            self.result = DEALER_WIN
        return self.result

    @property
    def can_double(self):
        """Round-level rule: only on the first two cards of a round still in play."""
        return not self.is_over and len(self.player) == 2

    def double(self):
        """One more card, then the dealer plays (unless the player busts)."""
        if not self.can_double:
            raise ValueError("Double is only allowed on the first two cards")
        if self.is_split:
            self.doubled[self.active] = True
            self.player.append(self.deck.draw())
            self._finish_hand()
            return self.result
        self.player.append(self.deck.draw())
        if hand_value(self.player) > 21:
            self.result = DEALER_WIN
            return self.result
        return self.stand()

    def stand(self):
        self._check_active()
        if self.is_split:
            self._finish_hand()
            return self.result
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
