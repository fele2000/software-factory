from blackjack.rules.round import Round, PLAYER_WIN, PUSH

STARTING_CHIPS = 1000


class Game:
    """Chip balance and betting around rounds."""

    def __init__(self):
        self.balance = STARTING_CHIPS
        self.round = None
        self.bet = 0

    @property
    def is_over(self):
        """True when the balance is 0 and no round is in progress."""
        return self.balance == 0 and not self._round_active()

    def _round_active(self):
        return self.round is not None and not self.round.is_over

    def start_round(self, bet, deck=None):
        if self._round_active():
            raise ValueError("A round is already in progress")
        if self.is_over:
            raise ValueError("The game is over")
        if type(bet) is not int or bet < 1 or bet > self.balance:
            raise ValueError(f"Bet must be a whole number from 1 to {self.balance}")
        self.balance -= bet
        self.bet = bet
        self.round = Round(deck)
        self._settle()
        return self.round

    def hit(self):
        result = self.round.hit()
        self._settle()
        return result

    @property
    def can_double(self):
        """True on the first two cards when the remaining balance can pay the extra bet."""
        return self._round_active() and self.round.can_double and self.balance >= self.bet

    def double(self):
        if not self._round_active():
            raise ValueError("No round is in progress")
        if not self.round.can_double:
            raise ValueError("Double is only allowed on the first two cards")
        if self.balance < self.bet:
            raise ValueError("Not enough chips to double")
        self.balance -= self.bet
        self.bet *= 2
        result = self.round.double()
        self._settle()
        return result

    def stand(self):
        result = self.round.stand()
        self._settle()
        return result

    def _settle(self):
        r = self.round
        if not r.is_over:
            return
        if r.result == PLAYER_WIN:
            payout = self.bet + self.bet * 3 // 2 if r.player_natural else 2 * self.bet
            self.balance += payout
        elif r.result == PUSH:
            self.balance += self.bet
        self.bet = 0
