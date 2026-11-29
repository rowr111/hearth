"""Which language the pages are shown in: English (American) or Japanese.

A choice made on the pages' picker is kept in a cookie, and wins. Without one, the
browser's own languages decide (its Accept-Language header): of the two, the one it
ranks higher, in any region of it (a browser asking for ja-JP gets Japanese, and
one asking for en-GB the pages' American English), and English when it asks for
neither. Choosing the browser's own language on the picker clears the cookie
instead, so the pages follow the browser again.
"""

import html
from dataclasses import dataclass
from urllib.parse import urlencode

ENGLISH = "en"
# The cookie keeping the picker's choice, named for hearth: every site served from
# this machine shares its cookies, whatever its port. How long a choice is kept, in
# seconds.
COOKIE = "hearth_language"
KEPT_FOR = 365 * 24 * 60 * 60
# Where the picker's links send a choice.
PICKER_PATH = "/language"


@dataclass(frozen=True, slots=True)
class Language:
    """A language the pages can be in: its code (as in <html lang>), its label on
    the picker, and its name in itself, both as HTML (Japanese written as character
    references, so this file stays plain ASCII), and the locale its dates and times
    are written in (see when)."""

    code: str
    label: str
    name: str
    locale: str


LANGUAGES = {
    language.code: language
    for language in (
        Language("en", "ENG", "English", "en_US"),
        Language("ja", "&#x65E5;&#x672C;&#x8A9E;", "&#x65E5;&#x672C;&#x8A9E;", "ja_JP"),
    )
}


def from_browser(accept_language: str | None) -> str:
    """Of the two, the language the browser ranks higher in its Accept-Language
    header ("fr-FR, ja;q=0.9, en;q=0.8"), in any region of it, or English if it asks
    for neither. One it marks q=0 it does not want, and a part that cannot be read
    is left out."""
    ranked = []
    for order, part in enumerate((accept_language or "").split(",")):
        tag, _, parameters = part.partition(";")
        code = tag.strip().lower().partition("-")[0]
        weight = _weight(parameters)
        if code in LANGUAGES and weight is not None and weight > 0:
            ranked.append((-weight, order, code))
    return min(ranked)[2] if ranked else ENGLISH


def _weight(parameters: str) -> float | None:
    """A language's weight from its parameters ("q=0.8"): 1 if it has none, or None
    if it cannot be read."""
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
    """The language to answer a request in: the picker's choice in its cookie, if it
    names one of the two, or else the browser's (see from_browser)."""
    kept = _kept(cookie_header)
    return kept if kept in LANGUAGES else from_browser(accept_language)


def _kept(cookie_header: str | None) -> str | None:
    """The picker's choice in a request's Cookie header, if there is one. Read by
    hand rather than with http.cookies, which stops at the first cookie it cannot
    read, and other sites on this machine may set any cookies at all."""
    for part in (cookie_header or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE:
            return value.strip().strip('"')
    return None


def language_cookie(choice: str, accept_language: str | None) -> str:
    """The Set-Cookie header for choosing `choice` (one of LANGUAGES) on the picker:
    kept for a year, for every page of hearth's, and out of its scripts' reach; or,
    when the browser asks for that language anyway, clearing the cookie, so the
    pages follow the browser again."""
    keep = choice != from_browser(accept_language)
    value, age = (choice, KEPT_FOR) if keep else ("", 0)
    return f"{COOKIE}={value}; Max-Age={age}; Path=/; SameSite=Lax; HttpOnly"


def picker(current: str, back: str, label: str = "Language") -> str:
    """The picker, as HTML: a small dropdown made without scripts (a <details>),
    showing the `current` language, that opens to a link for each, the current one
    marked; each chooses its language and comes back to `back` (the page it is
    on). `label` is what it is called, in the page's language."""
    links = []
    for language in LANGUAGES.values():
        query = urlencode({"to": language.code, "back": back})
        marked = ' aria-current="true"' if language.code == current else ""
        links.append(
            f'<li><a href="{html.escape(f"{PICKER_PATH}?{query}")}" '
            f'hreflang="{language.code}" title="{language.name}"{marked}>'
            f"{language.label}</a></li>"
        )
    shown, called = LANGUAGES[current], html.escape(label)
    return (
        '<details class="languages">'
        f'<summary title="{called}" aria-label="{called}: {shown.name}">'
        f"{shown.label}</summary>"
        f"<ul>{''.join(links)}</ul></details>"
    )
