import random

RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]
SUITS = ["clubs", "diamonds", "hearts", "spades"]


class Card:
    def __init__(self, rank, suit):
        if rank not in RANKS:
            raise ValueError(f"Unknown rank: {rank!r}")
        if suit not in SUITS:
            raise ValueError(f"Unknown suit: {suit!r}")
        self._rank = rank
        self._suit = suit

    @property
    def rank(self):
        return self._rank

    @property
    def suit(self):
        return self._suit

    def __eq__(self, other):
        return isinstance(other, Card) and (self.rank, self.suit) == (other.rank, other.suit)

    def __hash__(self):
        return hash((self.rank, self.suit))

    def __repr__(self):
        return f"Card({self.rank!r}, {self.suit!r})"


class Deck:
    def __init__(self):
        self.cards = [Card(r, s) for s in SUITS for r in RANKS]

    def shuffle(self):
        random.shuffle(self.cards)

    def draw(self):
        if not self.cards:
            raise ValueError("Cannot draw from an empty deck")
        return self.cards.pop()

    def __len__(self):
        return len(self.cards)


def hand_value(cards):
    total = 0
    aces = 0
    for c in cards:
        if c.rank == "A":
            aces += 1
            total += 11
        elif c.rank in ("J", "Q", "K"):
            total += 10
        else:
            total += int(c.rank)
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total
