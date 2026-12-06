"""The About page's data (see api.about): its questions in order, each with its
answer; the pages of the view's menu, each with what it shows, its link in it; and
the sentence pointing friends to how logging in works, with its link; in each
language."""

from api_town import JUNIPER_IN_JAPANESE, in_japanese, strings

from hearth.site.api.about import about

# The questions' order, by the first words of each.
ASKED = [
    "Who is Juniper?",
    "Is someone controlling Juniper?",
    "Does Juniper change over time?",
    "What is on each page?",
    "What can I click in the town?",
    "Why is it night in the town when it is day here?",
    "Can I write to Juniper, or leave it a gift?",
    "What is kept about me?",
]
# The pages every view's menu has first, then the owner's own, and the Letters page
# anyone else has in their place.
EVERYONES = ["/", "/self", "/days", "/memories", "/details"]
OWNERS = ["/note", "/friends"]


def links(parts):
    """Where each link in a sentence's parts goes."""
    return [part["link"]["href"] for part in parts if isinstance(part, dict)]


def question(shown, first_words):
    """The question on the page that begins with `first_words`."""
    return next(q for q in shown["questions"] if q["question"].startswith(first_words))


def test_the_questions_come_in_order_each_with_its_answer_filled_in(town):
    _, owner, visitor = town
    for context in (owner, visitor):
        shown = about(context)
        assert [q["question"] for q in shown["questions"]] == ASKED
        assert shown["updated"].startswith("Updated ")
        assert not [text for text in strings(shown) if "{" in text]
    shown = about(visitor)
    who = question(shown, "Who is")["answer"]
    assert who[0].startswith("Juniper is a small raccoon who lives on its own")
    assert "the Keeper" in question(shown, "Is someone")["answer"][0]
    # Clicking in the town has a second paragraph: the speaker.
    assert len(question(shown, "What can I click")["answer"]) == 2
    assert question(shown, "What can I click")["answer"][1].startswith("On the Town")


def test_the_pages_are_listed_as_the_view_s_menu_has_them_with_what_each_shows(town):
    _, owner, visitor = town
    for context, menu in ((owner, EVERYONES + OWNERS), (visitor, EVERYONES)):
        pages = question(about(context), "What is on")["pages"]
        expected = menu if context is owner else [*menu, "/letters"]
        assert [links(page) for page in pages] == [[path] for path in expected]
    first = question(about(visitor), "What is on")["pages"][0]
    assert first[0] == {"link": {"href": "/", "text": "Town"}}
    assert first[1].startswith(": the town, live, with Juniper")
    # The other questions list no pages.
    others = [q for q in about(visitor)["questions"] if q["question"] != ASKED[3]]
    assert all(q["pages"] is None for q in others)


def test_what_is_kept_points_friends_to_how_logging_in_works(town):
    _, owner, visitor = town
    for context in (owner, visitor):
        shown = about(context)
        assert question(shown, "What is kept")["how"] == [
            "For friends who log in, ",
            {"link": {"href": "/logging-in", "text": "How logging in works"}},
            " says what else is kept, and for how long.",
        ]
        others = [q for q in shown["questions"] if q["question"] != ASKED[-1]]
        assert all(q["how"] is None for q in others)


def test_the_page_in_japanese_is_worded_in_japanese(town):
    _, _, visitor = town
    english = about(visitor)
    japanese = in_japanese(visitor)
    shown = about(japanese)
    words = japanese.words
    assert not [text for text in strings(shown) if "{" in text]
    assert JUNIPER_IN_JAPANESE in shown["questions"][0]["question"]
    for theirs, ours in zip(shown["questions"], english["questions"], strict=True):
        assert theirs["question"] != ours["question"]
        paragraphs = zip(theirs["answer"], ours["answer"], strict=True)
        assert all(ja != en for ja, en in paragraphs)
    pages = shown["questions"][3]["pages"]
    assert pages[0][0] == {"link": {"href": "/", "text": words.say("menu.town")}}
    how = shown["questions"][-1]["how"]
    assert {"link": {"href": "/logging-in", "text": words.say("door.how_title")}} in how
