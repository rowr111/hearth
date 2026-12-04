"""The keys of the things the resident knows and thinks about (see knowledge and
views): internal, never shown, each saying what the thing is, and which, by its own
key or id ("place:den", "letter:12")."""


def place_key(place: str) -> str:
    """The key of a place, by the place's own key."""
    return f"place:{place}"


def craft_key(craft: str) -> str:
    return f"craft:{craft}"


def person_key(person: str) -> str:
    return f"person:{person}"


def letter_key(letter_id: int) -> str:
    return f"letter:{letter_id}"


def pin_key(pin_id: int) -> str:
    return f"pin:{pin_id}"


def settled_key(statement_id: int) -> str:
    return f"settled:{statement_id}"


def view_key(view_id: int) -> str:
    return f"view:{view_id}"


def interest_key(interest_id: int) -> str:
    return f"interest:{interest_id}"


def find_key(find_id: int) -> str:
    return f"find:{find_id}"
