"""Which language the pages are shown in, English (American) or Japanese: the picker's
choice in a cookie, else the one the browser ranks higher, else English.
"""

from hearth.languages import ENGLISH, LANGUAGES

# The picker's cookie, named for hearth, as every site on this machine shares
# cookies whatever its port; how long a choice is kept, in seconds.
COOKIE = "hearth_language"
KEPT_FOR = 365 * 24 * 60 * 60
# Where the picker's links send a choice.
PICKER_PATH = "/language"


def from_browser(accept_language: str | None) -> str:
    """The language of the two the Accept-Language header ranks higher, in any region
    ("ja-JP" is Japanese), or English if it asks for neither; q=0 means not wanted."""
    ranked = []
    for order, part in enumerate((accept_language or "").split(",")):
        tag, _, parameters = part.partition(";")
        code = tag.strip().lower().partition("-")[0]
        weight = _weight(parameters)
        if code in LANGUAGES and weight is not None and weight > 0:
            ranked.append((-weight, order, code))
    return min(ranked)[2] if ranked else ENGLISH


def _weight(parameters: str) -> float | None:
    """Its weight from "q=0.8": 1 if it has none, None if it cannot be read."""
    for parameter in parameters.split(";"):
        name, _, value = parameter.strip().partition("=")
        if name.lower() == "q":
            try:
                weight = float(value)
            except ValueError:
                return None
            return weight if 0 <= weight <= 1 else None
    return 1.0


def chosen(cookie_header: str | None, accept_language: str | None) -> str:
    """The picker's choice from its cookie if valid, else the browser's language."""
    kept = _kept(cookie_header)
    return kept if kept in LANGUAGES else from_browser(accept_language)


def _kept(cookie_header: str | None) -> str | None:
    """The picker's choice in a Cookie header, if any. Read by hand: http.cookies stops
    at the first cookie it cannot read, and other sites here may set any."""
    for part in (cookie_header or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE:
            return value.strip().strip('"')
    return None


def language_cookie(choice: str, accept_language: str | None) -> str:
    """The Set-Cookie header for choosing `choice`, or one clearing the cookie when the
    browser asks for that language anyway, so the pages follow the browser again."""
    keep = choice != from_browser(accept_language)
    value, age = (choice, KEPT_FOR) if keep else ("", 0)
    return f"{COOKIE}={value}; Max-Age={age}; Path=/; SameSite=Lax; HttpOnly"
