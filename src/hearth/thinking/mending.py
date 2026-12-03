"""Choices at the workshop's shelf of half-mended things (see town.mending and
loop.workbench), with the small model.

Plain code decides when a choice is asked for, and keeps only what can be done of
what it answers. There are three, each with a short prompt of its own in the
resident's voice, each answered by the numbers of the list it is given:

- looking over the shelf: which thing to work on next, if it minds, and one it gives
  up on, if any, to put in storage (see look_over);
- the shelf full, as it brings something broken to it: which thing to put in
  storage for it, or to turn it down and put it back where it was found (see
  room_on_shelf);
- its collection full, as something is mended: which thing in it to let go for it
  (see room_in_collection).

The shelf is told in words, never numbers of goes (see town.mending's how_far), with
its latest note on each thing. With simple rules, or when the model cannot be asked, it has no
preference, gives up on nothing, turns down what it brought, and lets go the thing
it has paid least mind to (see finds).
"""

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from hearth.resident.character import Character
from hearth.resident.identity import Identity
from hearth.thinking.budget import Budget
from hearth.thinking.calls import allowed, ask_or_none
from hearth.thinking.prompts import introduction, own_texts
from hearth.thinking.providers.request import Provider, Request
from hearth.town.clock import town_moment
from hearth.town.finds import COLLECTION_SIZE, Found
from hearth.town.mending import SHELF_ROOM, HalfMended, how_far

log = logging.getLogger(__name__)

MAX_TOKENS = 1024


def _numbers(*names: str) -> dict[str, Any]:
    """The JSON shape of an answer of one number for each of `names`."""
    return {
        "type": "object",
        "properties": {name: {"type": "integer"} for name in names},
        "required": list(names),
        "additionalProperties": False,
    }


LOOK_OVER_SCHEMA = _numbers("next", "give_up")
STORE_SCHEMA = _numbers("store")
LET_GO_SCHEMA = _numbers("let_go")


@dataclass(frozen=True, slots=True)
class LookedOver:
    """What it made of the shelf, looking it over: the thing to work on next, by
    its number on the shelf (None if it does not mind), and the one it gives up on,
    by its number, if any (None for none)."""

    next: int | None = None
    give_up: int | None = None


class Mender(Protocol):
    def look_over(self, now: datetime, shelf: Sequence[HalfMended]) -> LookedOver:
        """What it makes of the shelf, looking it over."""
        ...

    def room_on_shelf(
        self, now: datetime, shelf: Sequence[HalfMended], brought: Found
    ) -> int | None:
        """The number on the full shelf of the thing to put in storage to make
        room for what it `brought`, or None to put that back instead."""
        ...

    def room_in_collection(
        self, now: datetime, collection: Sequence[Found], mended: Found
    ) -> int | None:
        """The number in its full collection of the thing to let go to make room
        for what it `mended`, or None for the one it has paid least mind to."""
        ...


class ScriptedMender:
    """With simple rules: no preference, nothing given up, what it brought to a
    full shelf turned down, and the thing it has paid least mind to let go."""

    def look_over(self, now: datetime, shelf: Sequence[HalfMended]) -> LookedOver:
        return LookedOver()

    def room_on_shelf(
        self, now: datetime, shelf: Sequence[HalfMended], brought: Found
    ) -> int | None:
        return None

    def room_in_collection(
        self, now: datetime, collection: Sequence[Found], mended: Found
    ) -> int | None:
        return None


class ModelMender:
    """Choosing at the shelf with the small model, so it never uses the big one;
    when it cannot be asked, as with simple rules."""

    def __init__(
        self,
        provider: Provider,
        identity: Identity,
        budget: Budget,
        character: Character | None = None,
    ) -> None:
        self.provider = provider
        self.identity = identity
        self.budget = budget
        self.character = character

    def look_over(self, now: datetime, shelf: Sequence[HalfMended]) -> LookedOver:
        data = self._ask(
            look_over_prompt(now, shelf), LOOK_OVER_SCHEMA, "look over the shelf"
        )
        if data is None:
            return LookedOver()
        return LookedOver(
            next=_number(data.get("next"), len(shelf)),
            give_up=_number(data.get("give_up"), len(shelf)),
        )

    def room_on_shelf(
        self, now: datetime, shelf: Sequence[HalfMended], brought: Found
    ) -> int | None:
        data = self._ask(
            room_on_shelf_prompt(now, shelf, brought),
            STORE_SCHEMA,
            "make room on the shelf",
        )
        return _number(data.get("store"), len(shelf)) if data else None

    def room_in_collection(
        self, now: datetime, collection: Sequence[Found], mended: Found
    ) -> int | None:
        data = self._ask(
            room_in_collection_prompt(now, collection, mended),
            LET_GO_SCHEMA,
            "make room in its collection",
        )
        return _number(data.get("let_go"), len(collection)) if data else None

    def _ask(self, prompt: str, schema: dict[str, Any], to: str) -> dict[str, Any]:
        """The answer, read, or empty when it cannot be asked or does not hold up."""
        model = self.provider.routine_model
        if not allowed(self.budget, model, to):
            return {}
        request = Request(
            model=model,
            system=mending_system_prompt(self.identity, own_texts(self.character)),
            prompt=prompt,
            max_tokens=MAX_TOKENS,
            effort="low",
            schema=schema,
        )
        text = ask_or_none(self.provider, self.budget, request, to)
        if text is None:
            return {}
        try:
            data = json.loads(text)
        except ValueError as error:
            log.warning("The choice at the shelf could not be used: %s", error)
            return {}
        return data if isinstance(data, dict) else {}


def _number(value: object, count: int) -> int | None:
    """A number on a list of `count`, if `value` is one (0, or anything else, is
    none)."""
    if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= count:
        return value
    return None


def mending_system_prompt(identity: Identity, own_lines: Sequence[str] = ()) -> str:
    return (
        f"{introduction(identity, own_lines)}\n\n"
        "In your workshop is your shelf of half-mended things: broken things you "
        "found and brought there to mend at the workbench, a go at a time. It holds "
        f"{SHELF_ROOM}. What you mend goes into your collection, on the shelf in "
        f"your den, which holds {COLLECTION_SIZE}. Something you give up on, you "
        "put in storage, and it is gone for good.\n\n"
        "Choose as yourself, as you like: by what draws you, what is nearly done, "
        "what has beaten you. Answer with the numbers on the list you are given."
    )


def _shelf_lines(shelf: Sequence[HalfMended]) -> list[str]:
    lines = []
    for number, thing in enumerate(shelf, start=1):
        far = how_far(thing)
        line = f"{number}. {thing.found.name}: {thing.found.wrong}. {far.capitalize()}."
        if thing.note:
            line += f' Your note after your last go at it: "{thing.note}"'
        lines.append(line)
    return lines


def look_over_prompt(now: datetime, shelf: Sequence[HalfMended]) -> str:
    return "\n".join(
        [
            f"It is {town_moment(now)}.",
            "",
            "You are looking over your shelf of half-mended things:",
            *_shelf_lines(shelf),
            "",
            "Answer with:",
            (
                "- next: the number of the one you want to work on next, or 0 if you "
                "do not mind;"
            ),
            (
                "- give_up: the number of one you give up on, to put in storage, or 0 "
                "for none (usually none)."
            ),
        ]
    )


def room_on_shelf_prompt(
    now: datetime, shelf: Sequence[HalfMended], brought: Found
) -> str:
    return "\n".join(
        [
            f"It is {town_moment(now)}.",
            "",
            (
                f"You have brought {brought.name} to the workshop to mend: "
                f"{brought.wrong}. But your shelf of half-mended things is full:"
            ),
            *_shelf_lines(shelf),
            "",
            "Answer with:",
            (
                "- store: the number of the one to put in storage to make room for "
                f"{brought.name}, or 0 to put {brought.name} back where you found it "
                "instead."
            ),
        ]
    )


def room_in_collection_prompt(
    now: datetime, collection: Sequence[Found], mended: Found
) -> str:
    return "\n".join(
        [
            f"It is {town_moment(now)}.",
            "",
            (
                f"You have just mended {mended.name}, and it goes into your collection. "
                "But your collection is full:"
            ),
            *(f"{number}. {found.name}" for number, found in enumerate(collection, 1)),
            "",
            "Answer with:",
            (
                "- let_go: the number of the one to let go, put back where you found "
                f"it, to make room for {mended.name}."
            ),
        ]
    )
