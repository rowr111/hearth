"""The pages' paths are the same in the app (app/src/paths.ts) as here (see paths):
each by the same name, and the same pages the app shows itself; and the owner's
own pages are the ones the front door keeps for the owner."""

import re

from hearth.config import PROJECT_ROOT
from hearth.site import paths

APP_PATHS = PROJECT_ROOT / "app" / "src" / "paths.ts"
FRONT_DOOR = PROJECT_ROOT / "frontdoor" / "src" / "front_door.php"
# A path the app names: export const WHO_IT_IS = "/self";
NAMED = re.compile(r'^export const ([A-Z_]+) = "([^"]*)";$', re.MULTILINE)
# The app's set of its pages, by their names.
PAGES = re.compile(r"APP_PAGES: ReadonlySet<string> = new Set\(\[([^\]]*)\]\)")
# The app's set of the owner's own pages, by their names.
OWNERS = re.compile(r"OWNER_PAGES: ReadonlySet<string> = new Set\(\[([^\]]*)\]\)")
# The front door's list of them: const OWNER_PAGES = ['/note', '/friends'];
DOOR_OWNERS = re.compile(r"^const OWNER_PAGES = \[([^\]]*)\];$", re.MULTILINE)


def test_the_app_names_each_page_s_path_as_hearth_does():
    source = APP_PATHS.read_text(encoding="utf-8")
    named = dict(NAMED.findall(source))
    assert named
    assert {name: getattr(paths, name, None) for name in named} == named
    [listed] = PAGES.findall(source)
    pages = {named[name.strip()] for name in listed.split(",") if name.strip()}
    assert pages == paths.APP_PAGES


def test_the_owner_s_own_pages_are_the_ones_the_front_door_keeps():
    source = APP_PATHS.read_text(encoding="utf-8")
    named = dict(NAMED.findall(source))
    [listed] = OWNERS.findall(source)
    owners = {named[name.strip()] for name in listed.split(",") if name.strip()}
    [kept] = DOOR_OWNERS.findall(FRONT_DOOR.read_text(encoding="utf-8"))
    assert owners
    assert owners == {page.strip().strip("'") for page in kept.split(",")}
