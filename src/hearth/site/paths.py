"""The pages, each by its path: every one the app shows (APP_PAGES), as the app has
them too (app/src/paths.ts, which a test keeps the same), and the front door's own
page on how logging in works, which pages here link to; the Town page with its
gift form open; and where a note is left, for whoever is looking (see note_page)."""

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


def note_page(visitor: bool) -> str:
    """Where a note to the resident is left: the owner's note page; or, for a
    `visitor`, the Letters page, where a friend's form is, and anyone else reads the
    letters."""
    return LETTERS if visitor else NOTE
