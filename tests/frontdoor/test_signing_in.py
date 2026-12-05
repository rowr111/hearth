"""Logging in at the front door (see its signing_in.php): the page a link opens, the
devices it logs in, logging out, who is logged in, and the page on how it works."""

import json
import sqlite3
import tomllib

import pytest
from front_door import (
    COOKIE,
    FRIEND,
    NEEDS_PHP,
    SHELL,
    ask,
    at_front_door,
    device_of,
    door_constant,
    from_door,
    invite,
    log_in,
    me,
    owner_link,
    push,
    revoke,
    used_up,
)

from hearth.config import PROJECT_ROOT

pytestmark = NEEDS_PHP

# The front door's own pages: the stylesheet, and nothing else.
DOOR_PAGE_POLICY = (
    "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'"
)


def welcome(port, token, headers=None):
    return ask(port, f"/welcome?invite={token}", headers=headers)


def devices(folder):
    conn = sqlite3.connect(folder / "store.sqlite3")
    try:
        return conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    finally:
        conn.close()


def test_a_link_opens_a_page_that_asks_and_uses_nothing_up(front_door, tmp_path):
    token = invite(tmp_path)
    for _ in range(4):
        status, headers, body = welcome(front_door, token)
        assert status == 200
        assert "Welcome, Mossy." in body
        assert f'<input type="hidden" name="invite" value="{token}">' in body
        assert '<button type="submit">Log in on this device</button>' in body
        assert f'<a href="/logging-in?invite={token}">How logging in works</a>' in body
        assert "Set-Cookie" not in headers
        assert headers["Content-Security-Policy"] == DOOR_PAGE_POLICY
        assert "<script" not in body
    assert devices(tmp_path) == 0


def test_logging_in_keeps_the_device_by_its_cookie_and_goes_to_the_town(
    front_door, tmp_path
):
    token = invite(tmp_path)
    status, headers, _ = log_in(front_door, token)
    assert (status, headers["Location"]) == (303, "/")
    device = device_of(headers)
    assert headers["Set-Cookie"] == (
        f"{COOKIE}={device}; Max-Age=31536000; Path=/; SameSite=Lax; HttpOnly"
    )
    assert me(front_door, device) == {
        "name": "Mossy",
        "logOut": "Log out",
        "how": "How logging in works",
    }
    # Neither the link nor the device can be read from what the front door keeps.
    kept = (tmp_path / "store.sqlite3").read_bytes()
    assert token.encode() not in kept
    assert device.encode() not in kept


def test_no_one_is_logged_in_without_a_device_s_cookie(front_door, tmp_path):
    assert me(front_door) == {"name": None}
    assert me(front_door, "0" * 64) == {"name": None}
    assert me(front_door, "not a token") == {"name": None}


def test_a_link_logs_in_on_so_many_devices_each_counted_for_good(front_door, tmp_path):
    token = invite(tmp_path, devices=2)
    first = device_of(log_in(front_door, token)[1])
    device_of(log_in(front_door, token)[1])
    # Logging out does not give the device back.
    ask(
        front_door,
        "/logout",
        "POST",
        {**from_door(front_door), "Cookie": f"{COOKIE}={first}"},
    )
    for status, headers, body in (
        log_in(front_door, token),
        welcome(front_door, token),
    ):
        assert status == 403
        assert "Set-Cookie" not in headers
        assert "This link has logged in on as many devices as it may." in body
    assert devices(tmp_path) == 2


@pytest.mark.parametrize("token", ["0" * 64, "not-a-token", ""])
def test_a_link_not_made_here_does_not_work(front_door, tmp_path, token):
    status, _, body = welcome(front_door, token)
    assert status == 404
    assert "This link no longer works. Ask the owner for a new one." in body
    assert log_in(front_door, token)[0] == 404
    assert devices(tmp_path) == 0


def test_a_revoked_link_stops_at_once_with_every_device_it_logged_in(
    front_door, tmp_path
):
    token = invite(tmp_path)
    device = device_of(log_in(front_door, token)[1])
    other = invite(tmp_path, person="1" * 8 + FRIEND[8:], name="Bea")
    bea = device_of(log_in(front_door, other)[1])
    revoke(tmp_path, FRIEND)
    assert me(front_door, device) == {"name": None}
    assert welcome(front_door, token)[0] == 404
    assert log_in(front_door, token)[0] == 404
    # Only theirs.
    assert me(front_door, bea)["name"] == "Bea"


def test_logging_out_ends_the_device_and_forgets_its_cookie(front_door, tmp_path):
    device = device_of(log_in(front_door, invite(tmp_path))[1])
    asked = {**from_door(front_door), "Cookie": f"{COOKIE}={device}"}
    status, headers, _ = ask(front_door, "/logout", "POST", asked)
    assert (status, headers["Location"]) == (303, "/")
    assert headers["Set-Cookie"] == (
        f"{COOKIE}=; Max-Age=0; Path=/; SameSite=Lax; HttpOnly"
    )
    assert me(front_door, device) == {"name": None}


@pytest.mark.parametrize("origin", ["https://elsewhere.example", None, "null"])
def test_logging_in_or_out_only_from_the_front_door_s_own_pages(
    front_door, tmp_path, origin
):
    token = invite(tmp_path)
    device = device_of(log_in(front_door, token)[1])
    sent = {"Content-Type": "application/x-www-form-urlencoded"}
    if origin is not None:
        sent["Origin"] = origin
    assert log_in(front_door, token, sent)[0] == 403
    assert devices(tmp_path) == 1
    sent["Cookie"] = f"{COOKIE}={device}"
    assert ask(front_door, "/logout", "POST", sent)[0] == 403
    assert me(front_door, device)["name"] == "Mossy"


@pytest.mark.parametrize("site", ["cross-site", "same-site", "none"])
def test_a_browser_saying_it_came_from_another_site_is_refused(
    front_door, tmp_path, site
):
    # With the front door's own Origin, as a page elsewhere on the same domain could
    # not send, but the browser says where it was sent from.
    token = invite(tmp_path)
    device = device_of(log_in(front_door, token)[1])
    sent = {**from_door(front_door), "Sec-Fetch-Site": site}
    assert log_in(front_door, token, sent)[0] == 403
    assert devices(tmp_path) == 1
    sent["Cookie"] = f"{COOKIE}={device}"
    assert ask(front_door, "/logout", "POST", sent)[0] == 403
    assert me(front_door, device)["name"] == "Mossy"
    # From this very site, it is taken.
    sent["Sec-Fetch-Site"] = "same-origin"
    assert ask(front_door, "/logout", "POST", sent)[0] == 303


def test_the_owner_s_link_made_anew_stops_the_one_before(front_door, tmp_path):
    first = owner_link(tmp_path)
    device = device_of(log_in(front_door, first)[1])
    # Named as hearth names the owner, once it has sent its words.
    assert me(front_door, device)["name"] == "the owner"
    push(front_door, "/from-hearth/shell", SHELL)
    assert me(front_door, device)["name"] == "Kit"
    assert "Hello there, Kit." in welcome(front_door, first)[2]
    second = owner_link(tmp_path)
    assert me(front_door, device) == {"name": None}
    assert welcome(front_door, first)[0] == 404
    # The owner's logs in on two.
    for _ in range(2):
        assert log_in(front_door, second)[0] == 303
    assert log_in(front_door, second)[0] == 403


def test_the_door_s_words_are_hearth_s_in_the_visitor_s_language(front_door, tmp_path):
    token = invite(tmp_path)
    push(front_door, "/from-hearth/shell", SHELL)
    japanese = {"Accept-Language": "ja"}
    _, _, body = welcome(front_door, token, japanese)
    assert '<html lang="ja">' in body
    # What hearth sent in Japanese, and its own English for the rest.
    assert '<button type="submit">Log in, in Japanese</button>' in body
    assert "Welcome, Mossy." in body
    assert "Hello there, Mossy." in welcome(front_door, token)[2]


def test_a_name_is_shown_as_text(front_door, tmp_path):
    token = invite(tmp_path, name="<b>Mossy</b> & co")
    body = welcome(front_door, token)[2]
    assert "Welcome, &lt;b&gt;Mossy&lt;/b&gt; &amp; co." in body
    assert "<b>" not in body


def test_a_link_s_token_is_escaped_on_its_pages_whatever_it_is(front_door, tmp_path):
    # A link's page shows its token only once it is a link's (64 hex digits), so this
    # one never reaches a page; escaped all the same.
    token = "\"'><script>x</script>&"
    code = (
        r"echo json_encode([\FrontDoor\escaped($given), "
        r"\FrontDoor\with_invite('/welcome', $given)]);"
    )
    done = at_front_door(tmp_path, code, token)
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads(done.stdout) == [
        "&quot;&apos;&gt;&lt;script&gt;x&lt;/script&gt;&amp;",
        "/welcome?invite=%22%27%3E%3Cscript%3Ex%3C%2Fscript%3E%26",
    ]


def test_how_logging_in_works_is_told_on_a_page_of_its_own(front_door, tmp_path):
    status, headers, body = ask(front_door, "/logging-in")
    assert status == 200
    assert headers["Content-Security-Policy"] == DOOR_PAGE_POLICY
    assert "<h1>How logging in works</h1>" in body
    assert "A friend&apos;s link logs in on up to 3 devices" in body
    assert "the owner&apos;s on up to 2" in body
    assert "Log out at the top right of any page" in body
    # What is kept, all of it: for the limits on trying too often too.
    assert "and nothing more" not in body
    assert "for ten minutes, the network address that logged in" in body
    # And of a friend's gifts, what the site keeps, and that it never tells who left
    # one anonymously.
    assert "sent a note or left a gift" in body
    assert "then no one is told who left it, not the owner and not" in body
    assert "which gifts you left, and when, for a day, only to count them" in body
    # And that the web host keeps its own logs, which the site cannot help.
    assert "keeps its own logs of every visit, with full addresses" in body
    # And what the browser itself remembers for the town, which the site never sees.
    assert "None of it is ever sent to the site." in body
    assert body.index("The only other cookie") < body.index("remembers a little")
    assert "{" not in body
    push(front_door, "/from-hearth/shell", SHELL)
    assert "Kit&apos;s on up to 2" in ask(front_door, "/logging-in")[2]


# --- Trying too often -------------------------------------------------------------

TOO_OFTEN = "Too many tries from here just now. Wait a few minutes and try again."


def php_at(folder, code, given=None):
    """What the PHP `code` at the front door kept in `folder` echoes, as JSON."""
    done = at_front_door(folder, code, given)
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads(done.stdout)


def tries(folder):
    conn = sqlite3.connect(folder / "store.sqlite3")
    try:
        return conn.execute("SELECT COUNT(*) FROM tries").fetchone()[0]
    finally:
        conn.close()


def test_a_device_logged_in_a_year_ago_is_logged_out(front_door, tmp_path):
    device = device_of(log_in(front_door, invite(tmp_path))[1])
    year = 365 * 24 * 60 * 60 * 1000
    conn = sqlite3.connect(tmp_path / "store.sqlite3")
    with conn:
        conn.execute("UPDATE sessions SET made_at = made_at - ?", (year - 60_000,))
    assert me(front_door, device)["name"] == "Mossy"
    with conn:
        conn.execute("UPDATE sessions SET made_at = made_at - 60000")
    # Its cookie copied elsewhere logs in no longer than it would have.
    assert me(front_door, device) == {"name": None}
    (ended,) = conn.execute("SELECT ended_at FROM sessions").fetchone()
    conn.close()
    assert ended is not None


def test_over_https_the_cookies_names_have_the_host_prefix(front_door, tmp_path):
    token = "a" * 64
    code = r"""
    $_SERVER['HTTPS'] = 'on';
    $_COOKIE = ['__Host-hearth_session' => $given, 'hearth_session' => 'b'];
    $prefixed = \FrontDoor\device_token();
    $_COOKIE = ['hearth_session' => $given];
    echo json_encode([
        \FrontDoor\session_cookie($given, 60),
        $prefixed,
        \FrontDoor\device_token(),
        \FrontDoor\language_cookie('ja', 'en', true),
        \FrontDoor\kept_language('hearth_language=en; __Host-hearth_language=ja', true),
        \FrontDoor\kept_language('hearth_language=ja', true),
        \FrontDoor\kept_language('hearth_language=ja', false),
    ]);
    """
    assert php_at(tmp_path, code, token) == [
        (
            f"__Host-hearth_session={token}; Max-Age=60; Path=/; SameSite=Lax; "
            "HttpOnly; Secure"
        ),
        token,
        # One without the prefix, as another site under the domain could set, is
        # not read over HTTPS.
        None,
        (
            "__Host-hearth_language=ja; Max-Age=31536000; Path=/; SameSite=Lax; "
            "HttpOnly; Secure"
        ),
        "ja",
        None,
        "ja",
    ]


def test_one_address_may_try_so_many_times_in_ten_minutes(front_door, tmp_path):
    code = (
        r"$said = []; for ($n = 0; $n < 11; $n++) "
        r"{ $said[] = \FrontDoor\tried($store, 'someone'); }"
        r"$said[] = \FrontDoor\tried($store, 'someone else'); echo json_encode($said);"
    )
    # Ten tries, and no more.
    assert php_at(tmp_path, code) == [True] * 10 + [False, True]
    # A try refused is not counted.
    assert tries(tmp_path) == 11
    # Ten minutes on, every try is forgotten.
    conn = sqlite3.connect(tmp_path / "store.sqlite3")
    with conn:
        conn.execute("UPDATE tries SET at = at - 600000")
    conn.close()
    assert php_at(tmp_path, r"echo json_encode(\FrontDoor\tried($store, 'someone'));")
    assert tries(tmp_path) == 1


def test_an_address_is_kept_only_scrambled_and_not_the_same_another_day(
    front_door, tmp_path
):
    code = r"""
    $day = strtotime('2026-12-01T00:00:00Z') * 1000;
    $key = fn ($address, $at) => \FrontDoor\address_key($config, $address, $at);
    echo json_encode([
        $key('203.0.113.7', $day),
        $key('203.0.113.7', $day + 23 * 3600 * 1000),
        $key('203.0.113.7', $day + 24 * 3600 * 1000),
        $key('203.0.113.8', $day),
        $key('::ffff:203.0.113.7', $day),
        $key('2001:db8:1:2:aaaa::1', $day),
        $key('2001:db8:1:2:bbbb::9', $day),
        $key('2001:db8:1:3::1', $day),
    ]);
    """
    (
        first,
        later_that_day,
        next_day,
        another,
        written_as_ipv6,
        home,
        same_home,
        another_home,
    ) = php_at(tmp_path, code)
    assert first == later_that_day == written_as_ipv6
    assert len({first, next_day, another}) == 3
    # An IPv6 address by its first 64 bits, as one home or phone has them all.
    assert home == same_home != another_home
    assert "203.0.113" not in first


def test_logging_in_too_often_from_one_address_is_refused(front_door, tmp_path):
    token = invite(tmp_path)
    used_up(tmp_path)
    status, _, body = log_in(front_door, token)
    assert status == 429
    assert TOO_OFTEN in body
    assert devices(tmp_path) == 0
    # Only this address: another may.
    conn = sqlite3.connect(tmp_path / "store.sqlite3")
    with conn:
        conn.execute("DELETE FROM tries")
    conn.close()
    used_up(tmp_path, "203.0.113.7")
    assert log_in(front_door, token)[0] == 303


def test_logging_out_is_never_held_back_nor_counted(front_door, tmp_path):
    device = device_of(log_in(front_door, invite(tmp_path))[1])
    used_up(tmp_path)
    out = {**from_door(front_door), "Cookie": f"{COOKIE}={device}"}
    status, headers, _ = ask(front_door, "/logout", "POST", out)
    assert status == 303
    assert headers["Set-Cookie"].startswith(f"{COOKIE}=; Max-Age=0")
    assert me(front_door, device) == {"name": None}
    # Nor does logging out, with a device or without, count toward anyone's tries.
    conn = sqlite3.connect(tmp_path / "store.sqlite3")
    with conn:
        conn.execute("DELETE FROM tries")
    conn.close()
    for _ in range(40):
        assert ask(front_door, "/logout", "POST", from_door(front_door))[0] == 303
    assert tries(tmp_path) == 0


def test_only_a_try_with_what_could_be_a_link_is_counted(front_door, tmp_path):
    for sent in ("", "not a link", "x" * 64, "0" * 63):
        status, _, body = log_in(front_door, sent)
        assert status == 404
        assert "This link no longer works." in body
    # Not even the database is opened for them.
    assert not (tmp_path / "store.sqlite3").exists()
    # One that could be, though it is no one's, is a try.
    assert log_in(front_door, "0" * 64)[0] == 404
    assert tries(tmp_path) == 1


def test_a_request_refused_as_from_elsewhere_is_not_counted(front_door, tmp_path):
    token = invite(tmp_path)
    elsewhere = {**from_door(front_door), "Origin": "https://elsewhere.example"}
    for _ in range(40):
        assert log_in(front_door, token, elsewhere)[0] == 403
    assert tries(tmp_path) == 0


def test_the_front_door_s_own_english_is_hearth_s():
    """The front door's words until hearth sends them (DOOR_WORDS) are the English
    wording's [door], with the owner and the resident named for when there is no
    one to name."""
    english = tomllib.loads(
        (PROJECT_ROOT / "web" / "words" / "en.toml").read_text(encoding="utf-8")
    )["door"]
    own = door_constant("sent.php", "DOOR_WORDS")
    assert own.pop("owner") == "the owner"
    assert own.pop("resident") == "the resident"
    assert own == english


def test_how_logging_in_works_leads_back_to_the_link_s_page(front_door, tmp_path):
    token = invite(tmp_path, devices=1)
    back = f'<a href="/welcome?invite={token}">Back to log in</a>'
    body = ask(front_door, f"/logging-in?invite={token}")[2]
    assert back in body
    assert body.index(back) < body.index('<a href="/">To the town</a>')
    # Not without a link that still logs in: none, one not made here, or used up.
    for path in (
        "/logging-in",
        f"/logging-in?invite={'0' * 64}",
        "/logging-in?invite=x",
    ):
        assert "Back to log in" not in ask(front_door, path)[2]
    log_in(front_door, token)
    assert "Back to log in" not in ask(front_door, f"/logging-in?invite={token}")[2]
    other = invite(tmp_path, person="1" * 8 + FRIEND[8:], name="Bea")
    revoke(tmp_path, "1" * 8 + FRIEND[8:])
    assert "Back to log in" not in ask(front_door, f"/logging-in?invite={other}")[2]


def test_a_link_s_page_lets_its_visitor_go_on_to_the_town_without_logging_in(
    front_door, tmp_path
):
    status, headers, body = welcome(front_door, invite(tmp_path))
    assert status == 200
    assert '<a href="/">Continue to the town without logging in</a>' in body
    assert "Set-Cookie" not in headers
    assert devices(tmp_path) == 0
