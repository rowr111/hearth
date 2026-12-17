"""The pages by path: every one the app shows (APP_PAGES, kept the same as
app/src/paths.ts by a test), and the few other places the pages link to."""

TOWN = "/"
DETAILS = "/details"
WHO_IT_IS = "/self"
DAYS = "/days"
MEMORIES = "/memories"
NOTE = "/note"
FRIENDS = "/friends"
LETTERS = "/letters"
ABOUT = "/about"
APP_PAGES = frozenset(
    {TOWN, DETAILS, WHO_IT_IS, DAYS, MEMORIES, NOTE, FRIENDS, LETTERS, ABOUT}
)

# Where the front door tells how logging in works.
HOW_LOGGING_IN_WORKS = "/logging-in"
# Where the Town page opens with the form to leave a gift open (see Gifts.tsx).
GIFT_OPEN = f"{TOWN}?gift=1"


def note_page(owner: bool) -> str:
    """Where a note is left: the `owner`'s note page; for anyone else, the Letters
    page, where a friend's form is and anyone reads the letters."""
    return NOTE if owner else LETTERS
