"""The pages' paths are the same in the app (app/src/paths.ts) as here (see paths):
each by the same name, and the same pages the app shows itself."""

import re

from hearth.config import PROJECT_ROOT
from hearth.site import paths

APP_PATHS = PROJECT_ROOT / "app" / "src" / "paths.ts"
# A path the app names: export const WHO_IT_IS = "/self";
NAMED = re.compile(r'^export const ([A-Z_]+) = "([^"]*)";$', re.MULTILINE)
# The app's set of its pages, by their names.
PAGES = re.compile(r"APP_PAGES: ReadonlySet<string> = new Set\(\[([^\]]*)\]\)")


def test_the_app_names_each_page_s_path_as_hearth_does():
    source = APP_PATHS.read_text(encoding="utf-8")
    named = dict(NAMED.findall(source))
    assert named
    assert {name: getattr(paths, name, None) for name in named} == named
    [listed] = PAGES.findall(source)
    pages = {named[name.strip()] for name in listed.split(",") if name.strip()}
    assert pages == paths.APP_PAGES
