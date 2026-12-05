"""What the tests of gifts share (see town.gifts): a gift of each kind, as the day's
might be, and another trinket."""

from hearth.town.gifts import Gift

# Something to eat, a trinket, and something to mend, with what is wrong with it.
CAKE = Gift("food", "a honey cake", "a honey cake wrapped in a fig leaf")
BELL = Gift("trinket", "a brass bell", "a brass bell on a red ribbon")
FROG = Gift("mend", "a wind-up frog", "a wind-up frog", "its key will not turn")
# Another trinket, for more than one gift of a kind.
SHELL = Gift("trinket", "a spiral shell", "a spiral shell, pink inside")
