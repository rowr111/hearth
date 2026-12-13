<?php

declare(strict_types=1);

/*
 * What hearth sent the front door to serve, kept in its data folder, out of the web
 * folder's reach: the public view's data in each language, the view of each who is
 * watching, the owner's or a friend's (each kept apart, and given only to them), and
 * the shell (the app's page and files, the stylesheet, the town's art and map, the
 * front door's own words in each language, and how many notes, and how many gifts, a
 * friend may leave in a day) with the version they make; and the pictures of the
 * resident's paintings, each once, by its number. Until
 * hearth has sent its words, the front door has its own, in English (DOOR_WORDS).
 * Nothing here takes a file name from what it is sent: data is
 * kept only for the paths in SENT_DATA, each in a file named there, and a view's
 * only for those in its view_data, in a folder named by whom it is for, the owner or
 * a friend's id, each checked first (and for a month of earlier letters asked for
 * with one of them, in a file named there with the month, checked to be one: see
 * kept_as); the app's
 * files are listed under names the front door gives them; and a painting's picture
 * is named by its number alone, checked to be one first. Every file is written
 * whole, beside the one it replaces and renamed over it, so a visitor never reads
 * half of one; a new shell goes in a folder of its own, the one before it kept a
 * while for visitors still reading it.
 */

namespace FrontDoor;

// The public view's data hearth sends, by the path (and query) the app asks for it
// at, each with the name of the file it is kept in.
const SENT_DATA = [
    '/api/frame' => 'frame',
    '/api/details' => 'details',
    '/api/self' => 'self',
    '/api/days' => 'days',
    '/api/days?thoughts=1' => 'days-thoughts',
    '/api/memories' => 'memories',
    '/api/town' => 'town',
    '/api/town/state' => 'town-state',
    '/api/town/cards' => 'town-cards',
    '/api/letters' => 'letters',
    '/api/about' => 'about',
];
// The views hearth sends of who is watching, only while they are (see watching): the
// owner's view's data, every page's, as the owner's own page has it, with the note
// page's and the Friends page's too; a friend's, what of the public view is theirs
// alone (Letters, with their form and their notes not yet shown to everyone, the
// town's cards, and the Town page's panels, with their gift form); and how long a
// piece of a view is given after it was sent, in seconds, and how long it is kept
// before it is deleted (see forget_old_views).
const OWNER_DATA = [...SENT_DATA, '/api/note' => 'note', '/api/friends' => 'friends'];
const FRIEND_DATA = [
    '/api/town' => 'town',
    '/api/town/cards' => 'town-cards',
    '/api/letters' => 'letters',
];
const VIEW_FRESH_FOR = 90;
const VIEW_KEPT_FOR = 2 * VIEW_FRESH_FOR;
// The data the app asks for with a month of earlier letters open ("?month=2026-11"),
// of these paths, in any view that has them (Letters, and the owner's note page).
// Hearth makes and sends a month only while someone is looking at it (see want), so
// each is kept in a file of its own, named for its path's and the month
// ("letters-2026-11", see kept_as), given only while fresh, as a view's pieces are,
// and deleted as they are (see forget_old_views).
const MONTH_PATHS = ['/api/letters', '/api/note'];
const MONTH_PATH = '~^(/api/[a-z]+)\?month=([0-9]{4}-(?:0[1-9]|1[0-2]))$~D';

// The types of the app's files that are kept, by extension, as hearth serves them;
// what an app's file may be called (in its build's assets folder, of one of those
// types); and the most a shell may have.
const APP_TYPES = [
    'js' => 'text/javascript; charset=utf-8',
    'css' => 'text/css; charset=utf-8',
];
const APP_FILE = '~^/assets/[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.(js|css)$~';
const MOST_APP_FILES = 100;
// What a shell's version may look like (hearth's are twelve hex digits).
const SHELL_VERSION = '~^[A-Za-z0-9._-]{1,64}$~';
// The resident's paintings, each a picture hearth painted, kept by its number as a
// WebP: what a number may look like, the file's ending, how a WebP begins (RIFF,
// four bytes of its size, then WEBP), and the most one may be.
const PAINTING_NUMBER = '~^[1-9][0-9]{0,9}$~';
const PAINTING_SUFFIX = '.webp';
const MOST_PAINTING_BYTES = 2 * 1024 * 1024;
// What the key of one of the front door's words may look like.
const WORD_KEY = '~^[a-z_]{1,40}$~';
// The front door's own words, until hearth sends them: the English of the [door]
// wording in hearth's web/words/en.toml (the tests keep the two the same), and the
// owner and the resident, named as hearth's pages name them.
const DOOR_WORDS = [
    'owner' => 'the owner',
    'resident' => 'the resident',
    'welcome_title' => 'Welcome',
    'welcome' => 'Welcome, {name}.',
    'welcome_explain' => 'This link logs you in on this device, so the town knows it is you.',
    'log_in' => 'Log in on this device',
    'link_gone' => 'This link no longer works. Ask {owner} for a new one.',
    'link_used_up' => 'This link has logged in on as many devices as it may. Ask {owner} for a new one.',
    'to_town' => 'To the town',
    'back_to_log_in' => 'Back to log in',
    'continue_without' => 'Continue to the town without logging in',
    'log_out' => 'Log out',
    'how_title' => 'How logging in works',
    'how_watching' => 'Anyone can watch the town without logging in. Logging in is for the friends {owner} has invited to write to {resident}, and for {owner}.',
    'how_link' => 'Each of you has a link of your own. Opening it shows a page that asks whether to log in on that device. Nothing happens until you press its button, so a link opened only to show a preview, as mail and chat apps do, changes nothing.',
    'how_devices' => "A friend's link logs in on up to {friend_devices} devices, and {owner}'s on up to {owner_devices}. Each device counts for good, even after you log out of it.",
    'how_cookie' => 'Logging in keeps one cookie on the device, for a year, which says only that it is you. The site keeps when the device logged in and when it was last seen. The only other cookie is the one that remembers your language, if you choose one.',
    'how_kept' => 'The browser also remembers a little for the town, on that device alone: which notes on the noticeboard you have seen, whether the sound is on, and whether you have seen the hints on what can be clicked. None of it is ever sent to the site.',
    'how_tries' => 'To slow down anyone trying too often, the site also keeps, for ten minutes, the network address that logged in, sent a note or left a gift, scrambled with a key that changes every day, and never as it is. The web host the site runs on keeps its own logs of every visit, with full addresses, as hosts do.',
    'how_log_out' => 'Log out at the top right of any page, and that device is logged out at once.',
    'how_new_link' => 'If your link stops working, or has logged in on all the devices it may, ask {owner} for a new one. {owner} can stop a link at any time, which logs out every device it logged in on.',
    'how_public' => 'Everything written to {resident}, and every reply, can be read by everyone who visits.',
    'how_gifts' => "A gift you leave in the willow's hollow shows your name to everyone, unless you leave it anonymously: then no one is told who left it, not {owner} and not {resident}. The site keeps which gifts you left, and when, for a day, only to count them, and then forgets.",
    'written_out' => 'You have written as many notes as a friend can for now. The page says when you can write again.',
    'gifted_out' => 'You have left as many gifts as a friend can for now. You can leave another a day after you left the first of these.',
    'gift_left' => 'You already left that one today; choose another.',
    'too_often' => 'Too many tries from here just now. Wait a few minutes and try again.',
];
// The most notes, or gifts, a friend may leave in a day that hearth may name (it
// names how many of each in the shell; see a_day), as hearth's config takes them.
const MOST_A_DAY = 100;

/**
 * Why data hearth sent cannot be taken, or null if it can: the public view's
 * (`data`, as {language: {path: JSON text}}, its paths in SENT_DATA), the views of
 * who is watching (`views`, each the same, by whom it is for, the owner or a friend
 * by id, its paths in their view_data), or both, and not nothing.
 */
function data_problem(array $sent): ?string
{
    $public = $sent['data'] ?? [];
    $views = $sent['views'] ?? [];
    if (!is_array($public) || !is_array($views) || ($public === [] && $views === [])) {
        return 'no data';
    }
    $all = [[$public, SENT_DATA]];
    foreach ($views as $person => $view) {
        if (!is_string($person) || ($person !== OWNER && !preg_match(FRIEND_ID, $person))) {
            return 'no one here';
        }
        if (!is_array($view)) {
            return 'not a view';
        }
        $all[] = [$view, view_data($person)];
    }
    foreach ($all as [$view, $kept]) {
        foreach ($view as $language => $paths) {
            if (!in_array($language, LANGUAGES, true) || !is_array($paths)) {
                return 'not a language here';
            }
            foreach ($paths as $path => $text) {
                if (!is_string($path) || kept_as($kept, $path) === null) {
                    return 'not a path here';
                }
                if (!is_string($text) || !json_validate($text)) {
                    return 'not JSON';
                }
            }
        }
    }
    return null;
}

/**
 * Keep data hearth sent (see data_problem), each in its own file, each view apart
 * from the public view's and from every other; and let go of the old pieces of views
 * (see forget_old_views).
 */
function keep_data(array $config, array $sent): void
{
    foreach ($sent['data'] ?? [] as $language => $paths) {
        foreach ($paths as $path => $text) {
            write_whole(data_file($config, $language, $path), $text);
        }
    }
    foreach ($sent['views'] ?? [] as $person => $view) {
        foreach ($view as $language => $paths) {
            foreach ($paths as $path => $text) {
                write_whole(data_file($config, $language, $path, $person), $text);
            }
        }
    }
    forget_old_views($config);
}

/**
 * Delete every piece of a view, and every month of the public view's (see
 * MONTH_PATHS), not sent for VIEW_KEPT_FOR, and the folders that leaves empty. It is
 * no longer given by then (see sent_data), and so nothing someone was shown, such
 * as a note of theirs waiting to be checked that was then discarded, stays here for
 * long once they stop watching, or may no longer watch; nor a month, with a letter
 * taken down since, once no one is looking at it.
 */
function forget_old_views(array $config): void
{
    $views = $config['data'] . '/sent-views';
    $months = $config['data'] . '/sent/*/*-[0-9][0-9][0-9][0-9]-[0-9][0-9].json';
    $old = time() - VIEW_KEPT_FOR;
    foreach ([...(glob($views . '/*/*/*.json') ?: []), ...(glob($months) ?: [])] as $file) {
        if (filemtime($file) < $old) {
            unlink($file);
        }
    }
    $languages = glob($views . '/*/*', GLOB_ONLYDIR) ?: [];
    $people = glob($views . '/*', GLOB_ONLYDIR) ?: [];
    // Each language's folder first, then the person's, once those are gone.
    foreach ([...$languages, ...$people] as $folder) {
        if (scandir($folder) === ['.', '..']) {
            rmdir($folder);
        }
    }
}

/**
 * The data last sent for `$path` in `$language`, as JSON text, in the view of
 * `$person` (the owner, or a friend by id) if one is given, else the public view; or
 * null if none has been. A view is sent only while its person is watching, and a
 * month (see MONTH_PATHS) only while someone is looking at it, and their every
 * piece at least once a minute then, so a piece sent longer ago than VIEW_FRESH_FOR
 * is not given, but asked again until hearth sends it anew.
 */
function sent_data(array $config, string $language, string $path, ?string $person = null): ?string
{
    $kept = $person === null ? SENT_DATA : view_data($person);
    if (!in_array($language, LANGUAGES, true) || kept_as($kept, $path) === null) {
        return null;
    }
    $file = data_file($config, $language, $path, $person);
    $whileWatched = $person !== null || is_month($path);
    if (!is_file($file) || ($whileWatched && filemtime($file) < time() - VIEW_FRESH_FOR)) {
        return null;
    }
    return (string) file_get_contents($file);
}

/**
 * The name of the file the data at `$path` is kept in, in a view whose data is
 * `$data` (SENT_DATA, or a view's: see view_data): the name `$data` gives it, or, for
 * one of MONTH_PATHS `$data` has, asked with a month open, that name with the month
 * ("letters-2026-11"); or null if the view has no such data.
 */
function kept_as(array $data, string $path): ?string
{
    if (array_key_exists($path, $data)) {
        return $data[$path];
    }
    if (!is_month($path, $month) || !array_key_exists($month[1], $data)) {
        return null;
    }
    return $data[$month[1]] . '-' . $month[2];
}

/**
 * Whether `$path` is one of MONTH_PATHS asked with a month open; if so, `$month`
 * is given the path and the month.
 */
function is_month(string $path, ?array &$month = null): bool
{
    return preg_match(MONTH_PATH, $path, $month) === 1 && in_array($month[1], MONTH_PATHS, true);
}

/**
 * The data of the view of `$person`, by path, each with the name of the file it is
 * kept in: the owner's, or a friend's, by their id. Raises InvalidArgumentException
 * for anyone else, so no folder is ever named from anything but those.
 */
function view_data(string $person): array
{
    if ($person === OWNER) {
        return OWNER_DATA;
    }
    if (preg_match(FRIEND_ID, $person)) {
        return FRIEND_DATA;
    }
    throw new \InvalidArgumentException('no one here');
}

/**
 * The file the data for `$path` in `$language` is kept in: the public view's, or, for
 * `$person`, their view's, in a folder of its own.
 */
function data_file(array $config, string $language, string $path, ?string $person = null): string
{
    $name = kept_as($person === null ? SENT_DATA : view_data($person), $path)
        ?? throw new \InvalidArgumentException('not a path here');
    if ($person === null) {
        return $config['data'] . '/sent/' . $language . '/' . $name . '.json';
    }
    return $config['data'] . '/sent-views/' . $person . '/' . $language . '/' . $name . '.json';
}

/**
 * Why a shell hearth sent cannot be taken, or null if it can: its version, the
 * app's page, its files by path, the stylesheet, and the town's art and map, all as
 * text, the art and map as JSON; the front door's words, by language and key, as
 * text; and how many notes, and how many gifts, a friend may leave in a day.
 */
function shell_problem(array $shell): ?string
{
    foreach (FRIEND_KINDS as ['a_day' => $rule]) {
        $most = $shell[$rule] ?? null;
        if (!is_int($most) || $most < 1 || $most > MOST_A_DAY) {
            return 'no ' . strtr($rule, '_', ' ');
        }
    }
    $words = $shell['words'] ?? null;
    if (!is_array($words)) {
        return 'no words';
    }
    foreach ($words as $language => $said) {
        if (!in_array($language, LANGUAGES, true) || !is_array($said)) {
            return 'not a language here';
        }
        foreach ($said as $key => $text) {
            if (!is_string($key) || !preg_match(WORD_KEY, $key) || !is_string($text)) {
                return 'not words';
            }
        }
    }
    if (!is_string($shell['version'] ?? null) || !preg_match(SHELL_VERSION, $shell['version'])) {
        return 'no version';
    }
    foreach (['page', 'stylesheet', 'art', 'map'] as $part) {
        if (!is_string($shell[$part] ?? null)) {
            return 'no ' . $part;
        }
    }
    if (!json_validate($shell['art']) || !json_validate($shell['map'])) {
        return 'not JSON';
    }
    $files = $shell['files'] ?? null;
    if (!is_array($files) || count($files) > MOST_APP_FILES) {
        return 'no files';
    }
    foreach ($files as $path => $text) {
        if (!is_string($path) || !preg_match(APP_FILE, $path) || !is_string($text)) {
            return 'not an app file';
        }
    }
    return null;
}

/**
 * Keep a shell hearth sent (see shell_problem) in a folder of its own, then make it
 * the one served, and let go of all but it and the one before.
 */
function keep_shell(array $config, array $shell): void
{
    $before = current_shell($config);
    $name = bin2hex(random_bytes(8));
    $folder = shells_folder($config) . '/' . $name;
    write_whole($folder . '/page.html', $shell['page']);
    write_whole($folder . '/style.css', $shell['stylesheet']);
    write_whole($folder . '/art.json', $shell['art']);
    write_whole($folder . '/map.json', $shell['map']);
    write_whole($folder . '/words.json', json_encode($shell['words'], JSON_THROW_ON_ERROR));
    $rules = [];
    foreach (FRIEND_KINDS as ['a_day' => $rule]) {
        $rules[$rule] = $shell[$rule];
    }
    write_whole($folder . '/rules.json', json_encode($rules, JSON_THROW_ON_ERROR));
    $listed = [];
    foreach (array_values(array_keys($shell['files'])) as $number => $path) {
        $extension = pathinfo($path, PATHINFO_EXTENSION);
        $file = $number . '.' . $extension;
        write_whole($folder . '/files/' . $file, $shell['files'][$path]);
        $listed[$path] = $file;
    }
    write_whole($folder . '/files.json', json_encode($listed, JSON_THROW_ON_ERROR));
    write_whole(
        shells_folder($config) . '/current.json',
        json_encode(['folder' => $name, 'version' => $shell['version']], JSON_THROW_ON_ERROR),
    );
    $keep = [$name, $before['folder'] ?? null];
    foreach (glob(shells_folder($config) . '/*', GLOB_ONLYDIR) ?: [] as $old) {
        $oldName = basename($old);
        if (!in_array($oldName, $keep, true) && preg_match('~^[0-9a-f]{16}$~', $oldName)) {
            remove_folder($old);
        }
    }
}

/**
 * The shell served now, as {"folder", "version"}, or null before hearth has sent
 * one.
 */
function current_shell(array $config): ?array
{
    $file = shells_folder($config) . '/current.json';
    if (!is_file($file)) {
        return null;
    }
    $current = json_decode((string) file_get_contents($file), true);
    return is_array($current) ? $current : null;
}

/**
 * A part of the shell served now (`$part`: 'page.html', 'style.css', 'art.json' or
 * 'map.json', or what else it keeps: 'words.json', 'files.json' or 'rules.json'), or
 * null before hearth has sent one.
 */
function shell_part(array $config, string $part): ?string
{
    $current = current_shell($config);
    if ($current === null) {
        return null;
    }
    $file = shells_folder($config) . '/' . $current['folder'] . '/' . $part;
    return is_file($file) ? (string) file_get_contents($file) : null;
}

/**
 * One of the app's files in the shell served now, by the path it is served at, as
 * [its body, its type], or null if it has none by that path.
 */
function app_file(array $config, string $path): ?array
{
    $listed = shell_part($config, 'files.json');
    if ($listed === null || !preg_match(APP_FILE, $path, $match)) {
        return null;
    }
    $file = json_decode($listed, true)[$path] ?? null;
    $current = current_shell($config);
    if (!is_string($file) || $current === null) {
        return null;
    }
    $body = shells_folder($config) . '/' . $current['folder'] . '/files/' . $file;
    return is_file($body) ? [(string) file_get_contents($body), APP_TYPES[$match[1]]] : null;
}

/**
 * The front door's own words in `$language`, by key: as hearth last sent them, over
 * its own in English (DOOR_WORDS), so none is ever missing.
 */
function door_words(array $config, string $language): array
{
    $sent = shell_part($config, 'words.json');
    $words = $sent === null ? [] : json_decode($sent, true);
    $said = is_array($words) ? ($words[$language] ?? $words[ENGLISH] ?? []) : [];
    return [...DOOR_WORDS, ...(is_array($said) ? $said : [])];
}

/**
 * How many of something a friend may leave in a day, by the rule that says it (one
 * of FRIEND_KINDS' a_day: "notes_a_day", "gifts_a_day"), as hearth last said in its
 * shell, or null before it has sent one: until then no friend's note or gift is
 * taken.
 */
function a_day(array $config, string $rule): ?int
{
    $sent = shell_part($config, 'rules.json');
    $rules = $sent === null ? null : json_decode($sent, true);
    $most = is_array($rules) ? ($rules[$rule] ?? null) : null;
    return is_int($most) ? $most : null;
}

function shells_folder(array $config): string
{
    return $config['data'] . '/shells';
}

/**
 * Why a painting hearth sent cannot be taken, or null if it can: its number, and
 * its picture, a WebP of at most MOST_PAINTING_BYTES, as base64.
 */
function painting_problem(array $sent): ?string
{
    $number = $sent['number'] ?? null;
    if (!is_int($number) || !preg_match(PAINTING_NUMBER, (string) $number)) {
        return 'no number';
    }
    $picture = is_string($sent['picture'] ?? null) ? base64_decode($sent['picture'], true) : false;
    if (
        $picture === false
        || strlen($picture) > MOST_PAINTING_BYTES
        || substr($picture, 0, 4) !== 'RIFF'
        || substr($picture, 8, 4) !== 'WEBP'
    ) {
        return 'not a picture';
    }
    return null;
}

/**
 * Keep a painting hearth sent (see painting_problem), as <number>.webp, a name made
 * here from its number alone.
 */
function keep_painting(array $config, array $sent): void
{
    $picture = base64_decode($sent['picture'], true);
    write_whole(paintings_folder($config) . '/' . $sent['number'] . PAINTING_SUFFIX, $picture);
}

/**
 * The numbers of the paintings kept here, in order, so hearth sends only those it
 * does not have.
 *
 * @return list<int>
 */
function paintings_held(array $config): array
{
    $folder = paintings_folder($config);
    if (!is_dir($folder)) {
        return [];
    }
    $held = [];
    foreach (scandir($folder) ?: [] as $name) {
        if (preg_match('~^([1-9][0-9]{0,9})\.webp$~', $name, $found)) {
            $held[] = (int) $found[1];
        }
    }
    sort($held);
    return $held;
}

/**
 * The picture of the painting `$number` (as PAINTING_NUMBER says a number is), or
 * null if none is kept by it.
 */
function painting_picture(array $config, string $number): ?string
{
    if (!preg_match(PAINTING_NUMBER, $number)) {
        return null;
    }
    $file = paintings_folder($config) . '/' . $number . PAINTING_SUFFIX;
    if (!is_file($file)) {
        return null;
    }
    $picture = file_get_contents($file);
    return $picture === false ? null : $picture;
}

function paintings_folder(array $config): string
{
    return $config['data'] . '/paintings';
}

/**
 * Write `$text` to `$file` whole: beside it first, then renamed over it, so no one
 * ever reads half of it. Its folder is made if need be, for the front door alone.
 */
function write_whole(string $file, string $text): void
{
    $folder = dirname($file);
    if (!is_dir($folder) && !mkdir($folder, 0700, true) && !is_dir($folder)) {
        throw new \RuntimeException('cannot make a folder to keep what was sent');
    }
    $part = $file . '.' . bin2hex(random_bytes(6)) . '.part';
    if (file_put_contents($part, $text) !== strlen($text) || !rename($part, $file)) {
        @unlink($part);
        throw new \RuntimeException('cannot keep what was sent');
    }
}

function remove_folder(string $folder): void
{
    foreach (scandir($folder) ?: [] as $name) {
        if ($name === '.' || $name === '..') {
            continue;
        }
        $path = $folder . '/' . $name;
        if (is_dir($path) && !is_link($path)) {
            remove_folder($path);
        } else {
            unlink($path);
        }
    }
    rmdir($folder);
}
