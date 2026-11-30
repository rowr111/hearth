from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from hearth import storage
from hearth.config import PROJECT_ROOT
from hearth.mail.letters import Letters
from hearth.mail.people import People
from hearth.resident.identity import Identity
from hearth.site.friends import render_friends_page, revoke_invite
from hearth.site.pages import load_page_context
from hearth.site.when import real_time_html
from hearth.town.clock import ManualClock, real_time
from hearth.town.world import load_town

TOWN = load_town(PROJECT_ROOT / "content" / "places.toml")
RESIDENT = Identity(name="Juniper", species="raccoon", lines=())
MORNING = datetime(2026, 11, 30, 9).astimezone()


@pytest.fixture
def friends(tmp_path):
    path = tmp_path / "hearth.sqlite3"
    conn = storage.connect(path)
    context = load_page_context(path, TOWN, RESIDENT, ManualClock(MORNING))
    yield conn, People(conn), context
    conn.close()


def when(context, at):
    return real_time_html(context.words, real_time(context.clock, at))


def test_with_no_friends_yet_the_page_says_so_and_never_reloads_itself(friends):
    _, _, context = friends
    page = render_friends_page(context)
    assert '<a href="/friends" aria-current="page">Friends</a>' in page
    assert "No friends yet." in page
    assert "Invites revoked" not in page
    assert 'http-equiv="refresh"' not in page


def test_each_friend_is_listed_with_when_they_came_and_their_notes(friends):
    conn, people, context = friends
    came = MORNING - timedelta(days=3)
    mossy = people.add("Mossy", came)
    bea = people.add("Bea", came)
    letters = Letters(conn)
    for days, text in ((2, "Hello!"), (1, "Again!")):
        note = letters.leave(mossy.id, MORNING - timedelta(days=days), text)
        letters.screened(note, True, MORNING)
    page = render_friends_page(context)
    assert "Held for you" not in page
    assert page.index("<strong>Bea</strong>") < page.index("<strong>Mossy</strong>")
    assert f"joined {when(context, came)}" in page
    assert f"2 notes, the latest {when(context, MORNING - timedelta(days=1))}" in page
    assert "no notes yet" in page
    assert f'<a href="/friends?revoke={mossy.id}">Revoke invite</a>' in page
    assert f'<a href="/friends?revoke={bea.id}">Revoke invite</a>' in page


def test_a_search_shows_only_the_names_with_its_words_in_them(friends):
    _, people, context = friends
    people.add("Moss Y", MORNING)
    people.add("Bea", MORNING)
    page = render_friends_page(context, search="mossy")
    assert "<strong>Moss Y</strong>" in page
    assert "<strong>Bea</strong>" not in page
    assert 'value="mossy"' in page
    assert "Names with &quot;mossy&quot; in them." in page
    assert '<a href="/friends">Show everyone</a>' in page
    page = render_friends_page(context, search="nobody")
    assert "No one&#x27;s name has that in it." in page
    # Words with no letters or digits search for nothing.
    page = render_friends_page(context, search=" %_ ")
    assert "<strong>Bea</strong>" in page
    assert "Show everyone" not in page


def test_the_search_words_are_escaped(friends):
    _, _, context = friends
    page = render_friends_page(context, search='"><b>hi</b>')
    assert "<b>hi</b>" not in page
    assert 'value="&quot;&gt;&lt;b&gt;hi&lt;/b&gt;"' in page


def test_revoking_asks_once_more_with_a_form_carrying_the_token(friends):
    _, people, context = friends
    mossy = people.add("Mossy", MORNING)
    page = render_friends_page(context, revoking=mossy.id)
    assert "Revoke Mossy&#x27;s invite?" in page
    assert "This cannot be undone" in page
    assert '<form method="post" action="/friends">' in page
    assert f'name="token" value="{context.token}"' in page
    assert f'name="person" value="{mossy.id}"' in page
    assert '<a href="/friends">Keep it</a>' in page
    # Nothing is asked about no one.
    assert "Revoke the invite" not in render_friends_page(context, revoking="nobody")


def test_a_revoked_friend_is_listed_apart_and_cannot_be_revoked_again(friends):
    _, people, context = friends
    mossy = people.add("Mossy", MORNING - timedelta(days=3))
    people.add("Bea", MORNING)
    revoked_at = MORNING - timedelta(days=1)
    people.revoke(mossy.id, revoked_at)
    page = render_friends_page(context, revoking=mossy.id)
    assert "Revoke the invite" not in page
    revoked = page[page.index('<section class="revoked">') :]
    assert "<h2>Invites revoked</h2>" in revoked
    assert "<strong>Mossy</strong>" in revoked
    assert f"invite revoked {when(context, revoked_at)}" in revoked
    assert f"/friends?revoke={mossy.id}" not in page
    assert "<strong>Bea</strong>" not in revoked


def test_word_comes_back_that_an_invite_was_just_revoked(friends):
    _, people, context = friends
    mossy = people.add("Mossy", MORNING)
    assert "invite is revoked" not in render_friends_page(context, revoked=mossy.id)
    people.revoke(mossy.id, MORNING)
    page = render_friends_page(context, revoked=mossy.id)
    assert '<p class="sent">Mossy&#x27;s invite is revoked.</p>' in page


def test_revoking_an_invite_is_for_good_and_says_when(friends):
    conn, people, context = friends
    mossy = people.add("Mossy", MORNING - timedelta(days=1))
    revoked = revoke_invite(context, mossy.id)
    assert revoked is not None
    assert revoked.revoked_at == MORNING
    assert revoke_invite(context, "nobody") is None
    conn.commit()  # see what was written through the other connection
    assert people.get(mossy.id).revoked_at == MORNING


def test_the_page_comes_in_japanese_too(friends):
    _, people, context = friends
    people.add("Mossy", MORNING)
    page = render_friends_page(replace(context, language="ja"))
    assert '<html lang="ja">' in page
    assert "<strong>Mossy</strong>" in page
