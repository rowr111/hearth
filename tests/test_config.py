import pytest

from hearth.config import (
    DEFAULT_DAILY_ALLOWANCE_USD,
    PROJECT_ROOT,
    ConfigError,
    DataPaths,
    FriendLimits,
    FrontDoorHost,
    SearchChoice,
    SearchWay,
    load_config,
    load_front_door_host,
    parse_front_door,
)


def test_missing_settings_use_defaults():
    config = load_config({})
    assert config.paths.root == PROJECT_ROOT / "data"
    assert config.daily_allowance_usd == DEFAULT_DAILY_ALLOWANCE_USD


@pytest.mark.parametrize("blank", ["", "  "])
def test_empty_settings_use_defaults(blank):
    settings = (
        "HEARTH_DATA_DIR",
        "HEARTH_DAILY_ALLOWANCE_USD",
        "HEARTH_LATITUDE",
        "HEARTH_LONGITUDE",
        "HEARTH_WEATHER_PLACE",
        "HEARTH_WEATHER_PLACE_JA",
        "HEARTH_PACE",
        "HEARTH_PROVIDER",
        "HEARTH_PROVIDER_ADDRESS",
        "HEARTH_WRITING_MODEL",
        "HEARTH_ROUTINE_MODEL",
        "HEARTH_SEARCH",
        "HEARTH_SEARXNG_ADDRESS",
        "HEARTH_FRONT_DOOR_URL",
        "HEARTH_FRIEND_NOTES_A_DAY",
        "HEARTH_FRIEND_GIFTS_A_DAY",
    )
    assert load_config(dict.fromkeys(settings, blank)) == load_config({})


def test_no_provider_is_assumed():
    assert load_config({}).provider.name is None
    assert load_config({"HEARTH_PROVIDER": " "}).provider.name is None
    assert load_config({"HEARTH_PROVIDER": " local "}).provider.name == "local"


def test_the_provider_s_address_is_its_own_unless_one_is_given():
    assert load_config({}).provider.address is None
    assert load_config({"HEARTH_PROVIDER_ADDRESS": ""}).provider.address is None
    given = {"HEARTH_PROVIDER_ADDRESS": " http://localhost:1234/v1 "}
    assert load_config(given).provider.address == "http://localhost:1234/v1"


def test_no_models_chosen_means_the_provider_s_own():
    for environ in ({}, {"HEARTH_WRITING_MODEL": " ", "HEARTH_ROUTINE_MODEL": ""}):
        config = load_config(environ)
        assert (config.provider.writing, config.provider.routine) == (None, None)


def test_the_models_chosen_are_read():
    config = load_config(
        {"HEARTH_WRITING_MODEL": " big-model ", "HEARTH_ROUTINE_MODEL": "small-model"}
    )
    assert (config.provider.writing, config.provider.routine) == (
        "big-model",
        "small-model",
    )


def test_relative_data_dir_is_inside_the_project():
    config = load_config({"HEARTH_DATA_DIR": "elsewhere/data"})
    assert config.paths.root == PROJECT_ROOT / "elsewhere" / "data"


def test_absolute_data_dir_is_kept(tmp_path):
    config = load_config({"HEARTH_DATA_DIR": str(tmp_path)})
    assert config.paths.root == tmp_path


def test_allowance_is_read():
    assert load_config({"HEARTH_DAILY_ALLOWANCE_USD": "2.5"}).daily_allowance_usd == 2.5


def test_zero_allowance_is_allowed():
    assert load_config({"HEARTH_DAILY_ALLOWANCE_USD": "0"}).daily_allowance_usd == 0


@pytest.mark.parametrize("value", ["lots", "-1", "nan", "inf"])
def test_bad_allowance_is_refused(value):
    with pytest.raises(ConfigError, match="HEARTH_DAILY_ALLOWANCE_USD"):
        load_config({"HEARTH_DAILY_ALLOWANCE_USD": value})


def test_create_makes_the_folder_tree(tmp_path):
    paths = DataPaths(tmp_path / "data")
    paths.create()
    for folder in paths.folders():
        assert folder.is_dir()
    assert (tmp_path / "data" / "works" / "instruments").is_dir()
    paths.create()  # running it again is harmless


def test_database_lives_at_the_top_of_the_data_folder(tmp_path):
    assert DataPaths(tmp_path).database == tmp_path / "hearth.sqlite3"


def test_no_location_means_no_weather():
    assert load_config({}).location is None
    assert load_config({"HEARTH_LATITUDE": "", "HEARTH_LONGITUDE": ""}).location is None


def test_the_location_is_kept_only_roughly():
    config = load_config({"HEARTH_LATITUDE": "51.5074", "HEARTH_LONGITUDE": "-0.1278"})
    assert config.location == (51.5, -0.1)


def test_the_weather_s_place_is_named_only_in_the_languages_given():
    assert load_config({}).weather_places == {}
    blank = {"HEARTH_WEATHER_PLACE": "  ", "HEARTH_WEATHER_PLACE_JA": ""}
    assert load_config(blank).weather_places == {}
    assert load_config({"HEARTH_WEATHER_PLACE": " London "}).weather_places == {
        "en": "London"
    }
    # "Tokyo", in Japanese.
    tokyo = chr(0x6771) + chr(0x4EAC)
    both = {"HEARTH_WEATHER_PLACE": "Tokyo", "HEARTH_WEATHER_PLACE_JA": f" {tokyo} "}
    assert load_config(both).weather_places == {"en": "Tokyo", "ja": tokyo}


@pytest.mark.parametrize(
    ("latitude", "longitude", "problem"),
    [
        ("51.5", "", "both"),
        ("", "-0.1", "both"),
        ("north", "-0.1", "HEARTH_LATITUDE must be a number"),
        ("91", "0", "HEARTH_LATITUDE must be from -90 to 90"),
        ("0", "-181", "HEARTH_LONGITUDE must be from -180 to 180"),
        ("nan", "0", "HEARTH_LATITUDE"),
    ],
)
def test_a_bad_location_is_refused(latitude, longitude, problem):
    with pytest.raises(ConfigError, match=problem):
        load_config({"HEARTH_LATITUDE": latitude, "HEARTH_LONGITUDE": longitude})


def test_the_pace_defaults_to_eight_and_is_read():
    assert load_config({}).pace == 8.0
    assert load_config({"HEARTH_PACE": "24"}).pace == 24.0


@pytest.mark.parametrize("value", ["fast", "0", "-2", "inf"])
def test_a_bad_pace_is_refused(value):
    with pytest.raises(ConfigError, match="HEARTH_PACE"):
        load_config({"HEARTH_PACE": value})


def test_what_a_friend_may_leave_in_a_day_defaults_and_is_read():
    assert load_config({}).friends == FriendLimits(notes=3, gifts=2)
    empty = {"HEARTH_FRIEND_NOTES_A_DAY": " ", "HEARTH_FRIEND_GIFTS_A_DAY": ""}
    assert load_config(empty).friends == FriendLimits(notes=3, gifts=2)
    given = {"HEARTH_FRIEND_NOTES_A_DAY": "5", "HEARTH_FRIEND_GIFTS_A_DAY": "100"}
    assert load_config(given).friends == FriendLimits(notes=5, gifts=100)


@pytest.mark.parametrize(
    "name", ["HEARTH_FRIEND_NOTES_A_DAY", "HEARTH_FRIEND_GIFTS_A_DAY"]
)
@pytest.mark.parametrize("value", ["two", "1.5", "0", "-1", "101"])
def test_a_bad_number_a_friend_may_leave_in_a_day_is_refused(name, value):
    with pytest.raises(ConfigError, match=name):
        load_config({name: value})


def test_the_way_to_search_and_searxng_s_address_are_read():
    assert load_config({}).search == SearchChoice()
    config = load_config(
        {
            "HEARTH_SEARCH": " SearXNG ",
            "HEARTH_SEARXNG_ADDRESS": "http://localhost:8888",
        }
    )
    assert config.search == SearchChoice(SearchWay.SEARXNG, "http://localhost:8888")
    assert load_config({"HEARTH_SEARCH": "Claude"}).search.way is SearchWay.CLAUDE


def test_an_unknown_way_to_search_is_refused():
    with pytest.raises(ConfigError, match="HEARTH_SEARCH must be claude or searxng"):
        load_config({"HEARTH_SEARCH": "google"})


@pytest.mark.parametrize(
    "address", ["localhost:8888", "ftp://localhost", "http://", "http://host:port"]
)
def test_a_searxng_address_that_is_not_a_web_address_is_refused(address):
    with pytest.raises(ConfigError, match="HEARTH_SEARXNG_ADDRESS"):
        load_config({"HEARTH_SEARXNG_ADDRESS": address})


@pytest.mark.parametrize(
    ("way", "searches", "address", "chosen"),
    [
        (None, True, None, SearchWay.CLAUDE),
        (None, True, "http://localhost:8888", SearchWay.CLAUDE),
        (None, False, "http://localhost:8888", SearchWay.SEARXNG),
        (None, False, None, None),
        (SearchWay.SEARXNG, True, "http://localhost:8888", SearchWay.SEARXNG),
        (SearchWay.CLAUDE, True, "http://localhost:8888", SearchWay.CLAUDE),
    ],
)
def test_the_way_to_search_is_the_one_chosen_or_the_best_there_is(
    way, searches, address, chosen
):
    assert SearchChoice(way, address).way_for("claude", searches) is chosen


def test_a_way_to_search_that_cannot_work_is_refused():
    with pytest.raises(ConfigError, match="needs HEARTH_PROVIDER=claude: the local"):
        SearchChoice(SearchWay.CLAUDE, "http://localhost:8888").way_for("local", False)
    with pytest.raises(ConfigError, match="needs HEARTH_SEARXNG_ADDRESS"):
        SearchChoice(SearchWay.SEARXNG).way_for("claude", True)


# --- The front door's web host ------------------------------------------------------


def test_where_the_front_door_is_deployed_is_read_with_defaults():
    host = load_front_door_host(
        {
            "HEARTH_FRONT_DOOR_LOGIN": " keeper@shell.example.org ",
            "HEARTH_FRONT_DOOR_WEB": "example.org",
            "HEARTH_FRONT_DOOR_FOLDER": "",
            "HEARTH_FRONT_DOOR_PHP": "  ",
        }
    )
    assert host == FrontDoorHost(
        "keeper@shell.example.org", "example.org", "frontdoor", "php"
    )
    host = load_front_door_host(
        {
            "HEARTH_FRONT_DOOR_LOGIN": "keeper@shell.example.org",
            "HEARTH_FRONT_DOOR_WEB": "sites/example.org",
            "HEARTH_FRONT_DOOR_FOLDER": "door",
            "HEARTH_FRONT_DOOR_PHP": "/usr/local/php86/bin/php",
            "HEARTH_FRONT_DOOR_ADDRESS": "https://example.org/",
        }
    )
    assert (host.web, host.folder, host.php, host.address) == (
        "sites/example.org",
        "door",
        "/usr/local/php86/bin/php",
        "https://example.org",
    )


@pytest.mark.parametrize(
    "login", ["", "keeper", "keeper@", "-oProxyCommand=x@host", "kee per@host", "a@b;c"]
)
def test_a_login_that_is_not_user_at_host_is_refused(login):
    with pytest.raises(ConfigError, match="HEARTH_FRONT_DOOR_LOGIN"):
        load_front_door_host(
            {"HEARTH_FRONT_DOOR_LOGIN": login, "HEARTH_FRONT_DOOR_WEB": "example.org"}
        )


@pytest.mark.parametrize(
    "web",
    ["", "-rf", "../elsewhere", "a/../../b", "my site", "a;rm -rf ~", "$HOME", "'x'"],
)
def test_a_folder_that_is_not_a_plain_path_is_refused(web):
    with pytest.raises(ConfigError, match="HEARTH_FRONT_DOOR_WEB"):
        load_front_door_host(
            {
                "HEARTH_FRONT_DOOR_LOGIN": "keeper@shell.example.org",
                "HEARTH_FRONT_DOOR_WEB": web,
            }
        )


@pytest.mark.parametrize(
    "address", ["example.org", "http://example.org", "https://example.org/door"]
)
def test_a_website_address_not_https_at_the_top_of_its_site_is_refused(address):
    with pytest.raises(ConfigError, match="HEARTH_FRONT_DOOR_ADDRESS"):
        load_front_door_host(
            {
                "HEARTH_FRONT_DOOR_LOGIN": "keeper@shell.example.org",
                "HEARTH_FRONT_DOOR_WEB": "example.org",
                "HEARTH_FRONT_DOOR_ADDRESS": address,
            }
        )


# --- The front door's address -------------------------------------------------------


def test_the_front_door_s_address_is_read_without_a_slash_at_its_end():
    assert load_config({}).front_door is None
    assert load_config({"HEARTH_FRONT_DOOR_URL": " "}).front_door is None
    for address in ("http://127.0.0.1:8780", "http://127.0.0.1:8780/"):
        config = load_config({"HEARTH_FRONT_DOOR_URL": address})
        assert config.front_door == "http://127.0.0.1:8780"
    assert parse_front_door("https://example.org/") == "https://example.org"


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1:8780",
        "ftp://example.org",
        "http://",
        "http://[::1",
        "https://example.org/door",
        "https://example.org/?x=1",
        "https://example.org/#top",
        "https://keeper:secret@example.org",
    ],
)
def test_a_front_door_address_not_at_the_top_of_its_site_is_refused(address):
    with pytest.raises(ConfigError, match="HEARTH_FRONT_DOOR_URL"):
        load_config({"HEARTH_FRONT_DOOR_URL": address})


def test_a_front_door_is_reached_over_https_unless_it_is_on_this_machine():
    for here in ("http://127.0.0.1:8780", "http://localhost:8780", "http://[::1]:8780"):
        assert parse_front_door(here) == here
    for elsewhere in ("http://example.org", "http://192.168.1.20:8780"):
        with pytest.raises(ConfigError, match="must be https"):
            parse_front_door(elsewhere)
    assert parse_front_door("https://192.168.1.20") == "https://192.168.1.20"


def test_the_front_door_run_here_and_the_secret_are_in_the_data_folder(tmp_path):
    paths = DataPaths(tmp_path)
    assert paths.front_door == tmp_path / "frontdoor"
    assert paths.front_door_secret == tmp_path / "front-door-secret"
