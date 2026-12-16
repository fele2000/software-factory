from blackjack.rules.round import Round, PLAYER_WIN, PUSH

STARTING_CHIPS = 1000


class Game:
    """Chip balance and betting around rounds."""

    def __init__(self):
        self.balance = STARTING_CHIPS
        self.round = None
        self.bet = 0  # total chips at risk this round
        self.hand_bets = [0, 0]  # per hand after a split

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
        self.hand_bets = [0, 0]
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
        return (self._round_active() and self.round.can_double
                and self.balance >= self._active_bet())

    def _active_bet(self):
        r = self.round
        return self.hand_bets[r.active] if r.is_split else self.bet

    @property
    def can_split(self):
        """True for a pair when the balance covers a second bet equal to the original bet."""
        return self._round_active() and self.round.can_split and self.balance >= self.bet

    def split(self):
        if not self._round_active():
            raise ValueError("No round is in progress")
        if not self.round.can_split:
            raise ValueError("Split is only allowed on a pair of the same rank, once per round")
        if self.balance < self.bet:
            raise ValueError("Not enough chips to split")
        self.balance -= self.bet
        self.hand_bets = [self.bet, self.bet]
        self.bet *= 2
        self.round.split()
        self._settle()

    def double(self):
        if not self._round_active():
            raise ValueError("No round is in progress")
        if not self.round.can_double:
            raise ValueError("Double is only allowed on the first two cards")
        if self.balance < self._active_bet():
            raise ValueError("Not enough chips to double")
        if self.round.is_split:
            i = self.round.active
            self.balance -= self.hand_bets[i]
            self.hand_bets[i] *= 2
            self.bet = sum(self.hand_bets)
        else:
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
        if r.is_split:
            for bet, res in zip(self.hand_bets, r.hand_results):
                self.balance += 2 * bet if res == PLAYER_WIN else bet if res == PUSH else 0
            self.bet = 0
            return
        if r.result == PLAYER_WIN:
            payout = self.bet + self.bet * 3 // 2 if r.player_natural else 2 * self.bet
            self.balance += payout
        elif r.result == PUSH:
            self.balance += self.bet
        self.bet = 0
