"""The pages, each by its path: every one the app shows (APP_PAGES), as the app has
them too (app/src/paths.ts, which a test keeps the same), and the front door's own
page on how logging in works, which pages here link to."""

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
