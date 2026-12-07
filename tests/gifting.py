"""What the tests of gifts share (see town.gifts): a gift of each kind, as the day's
might be, and another trinket; and a day's gift ideas."""

from datetime import date

from hearth.town.gifts import Gift, GiftIdeas

# Something to eat, a trinket, and something to mend, with what is wrong with it.
CAKE = Gift("food", "a honey cake", "a honey cake wrapped in a fig leaf")
BELL = Gift("trinket", "a brass bell", "a brass bell on a red ribbon")
FROG = Gift("mend", "a wind-up frog", "a wind-up frog", "its key will not turn")
# Another trinket, for more than one gift of a kind.
SHELL = Gift("trinket", "a spiral shell", "a spiral shell, pink inside")


def ideas(day: date, theme: str = "the seaside") -> GiftIdeas:
    """A day's gift ideas, as few as a set is shown: two examples of each kind, and
    `theme` with two more themes, so days' can be told apart by it."""
    return GiftIdeas(
        day=day,
        examples={
            "food": ("a jar of quince jam", "a wedge of cheese"),
            "trinket": ("a felt mouse", "a copper ring"),
            "mend": ("a cuckoo clock", "a pair of spectacles"),
        },
        themes=(theme, "wool", "something round"),
    )
