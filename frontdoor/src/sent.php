<?php

declare(strict_types=1);

/*
 * What hearth sent the front door to serve, kept out of the web folder's reach: the
 * public view's data, each watcher's view (given only to them), the shell, and the
 * paintings and tunes by number.
 *
 * No file name is taken from what is sent: every name is made here from a checked
 * path, id or number. Every file is written whole and renamed into place, so no one
 * reads half of one.
 */

namespace FrontDoor;

// The public view's data, by the path the app asks for it at, with its file's name.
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
// The views sent of who is watching: the owner's, and a friend's (what of the public
// view is theirs alone). How long a piece of a view is given, and kept, in seconds.
const OWNER_DATA = [...SENT_DATA, '/api/note' => 'note', '/api/friends' => 'friends'];
const FRIEND_DATA = [
    '/api/town' => 'town',
    '/api/town/cards' => 'town-cards',
    '/api/letters' => 'letters',
];
const VIEW_FRESH_FOR = 90;
const VIEW_KEPT_FOR = 2 * VIEW_FRESH_FOR;
// What a month may look like, and the number of something the resident made: a
// piece of writing, a painting or a tune.
const MONTH = '~^[0-9]{4}-(?:0[1-9]|1[0-2])$~D';
const WORK_NUMBER = '~^[1-9][0-9]{0,9}$~D';
// The data asked for with something open ("/api/writing?work=12"), sent only while
// someone looks at it, as hearth's ASKED_DATA has them; kept as "writing-12".
const ASKED_DATA = [
    '/api/letters' => ['page' => '/api/letters', 'name' => 'letters', 'question' => 'month', 'answers' => MONTH],
    '/api/note' => ['page' => '/api/note', 'name' => 'note', 'question' => 'month', 'answers' => MONTH],
    '/api/writing' => ['page' => '/api/town/cards', 'name' => 'writing', 'question' => 'work', 'answers' => WORK_NUMBER],
];

// The app's files kept, by type and name, and the most a shell may have.
const APP_TYPES = [
    'js' => 'text/javascript; charset=utf-8',
    'css' => 'text/css; charset=utf-8',
];
const APP_FILE = '~^/assets/[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.(js|css)$~';
const MOST_APP_FILES = 100;
// What a shell's version may look like (hearth's are twelve hex digits).
const SHELL_VERSION = '~^[A-Za-z0-9._-]{1,64}$~';
// Paintings (WebP) and tunes' notes (JSON), each kept by its number, which never
// changes. The most a painting may be.
const PAINTINGS = ['folder' => 'paintings', 'suffix' => '.webp'];
const TUNES = ['folder' => 'tunes', 'suffix' => '.json'];
const MOST_PAINTING_BYTES = 2 * 1024 * 1024;
// What the key of one of the front door's words may look like.
const WORD_KEY = '~^[a-z_]{1,40}$~';
// The front door's own words until hearth sends them: the English of hearth's
// [door] wording (the tests keep the two the same).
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
    'away' => "This can't be sent just now. Try again later.",
    'waiting' => 'Sent. It will go through in a little while.',
];
// The most notes or gifts a day the shell may allow a friend.
const MOST_A_DAY = 100;

/**
 * Why data hearth sent cannot be taken, or null: the public view's (`data`, as
 * {language: {path: JSON text}}) and the watchers' (`views`), each path one its
 * view keeps.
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
 * Keep data hearth sent, each view apart, and let go of old pieces of views.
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
 * Delete every piece of a view, and all data asked for with something open, not
 * sent for VIEW_KEPT_FOR, so nothing once shown (a note since discarded, a letter
 * since taken down) stays long after no one looks.
 */
function forget_old_views(array $config): void
{
    $views = $config['data'] . '/sent-views';
    $asked = [];
    foreach (ASKED_DATA as ['name' => $name, 'answers' => $answers]) {
        foreach (glob($config['data'] . '/sent/*/' . $name . '-*.json') ?: [] as $file) {
            if (preg_match($answers, substr(basename($file, '.json'), strlen($name) + 1))) {
                $asked[] = $file;
            }
        }
    }
    $old = time() - VIEW_KEPT_FOR;
    foreach ([...(glob($views . '/*/*/*.json') ?: []), ...$asked] as $file) {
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
 * The data last sent for `$path` in `$language`, in `$person`'s view or the public
 * view; or null. A view's piece older than VIEW_FRESH_FOR is not given, as it is
 * resent every minute while watched, unless `$howeverOld`.
 */
function sent_data(
    array $config,
    string $language,
    string $path,
    ?string $person = null,
    bool $howeverOld = false,
): ?string {
    $kept = $person === null ? SENT_DATA : view_data($person);
    if (!in_array($language, LANGUAGES, true) || kept_as($kept, $path) === null) {
        return null;
    }
    $file = data_file($config, $language, $path, $person);
    $whileWatched = !$howeverOld && ($person !== null || asked_data($path) !== null);
    if (!is_file($file) || ($whileWatched && filemtime($file) < time() - VIEW_FRESH_FOR)) {
        return null;
    }
    return (string) file_get_contents($file);
}

/**
 * The name of the file `$path` is kept in, in a view whose data is `$data`; or
 * null if the view has no such data.
 */
function kept_as(array $data, string $path): ?string
{
    if (array_key_exists($path, $data)) {
        return $data[$path];
    }
    $asked = asked_data($path);
    if ($asked === null || !array_key_exists($asked['page'], $data)) {
        return null;
    }
    return $asked['name'];
}

/**
 * For one of ASKED_DATA's paths with something open ("/api/letters?month=2026-11"):
 * the page a view must have, and its file's name ("letters-2026-11"); else null.
 */
function asked_data(string $path): ?array
{
    [$at, $query] = array_pad(explode('?', $path, 2), 2, '');
    [$question, $answer] = array_pad(explode('=', $query, 2), 2, '');
    $asked = ASKED_DATA[$at] ?? null;
    if ($asked === null || $question !== $asked['question'] || !preg_match($asked['answers'], $answer)) {
        return null;
    }
    return ['page' => $asked['page'], 'name' => $asked['name'] . '-' . $answer];
}

/**
 * The data of `$person`'s view: the owner's or a friend's. Raises
 * InvalidArgumentException for anyone else.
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
 * The file `$path` in `$language` is kept in, in `$person`'s view or the public one.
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
 * Why a shell hearth sent cannot be taken, or null if it can.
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
 * Keep a shell in a folder of its own and serve it, keeping the one before for the
 * pages loaded from it.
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
    $current = ['folder' => $name, 'version' => $shell['version'], 'before' => $before['folder'] ?? null];
    write_whole(shells_folder($config) . '/current.json', json_encode($current, JSON_THROW_ON_ERROR));
    $keep = [$name, $before['folder'] ?? null];
    foreach (glob(shells_folder($config) . '/*', GLOB_ONLYDIR) ?: [] as $old) {
        $oldName = basename($old);
        if (!in_array($oldName, $keep, true) && preg_match('~^[0-9a-f]{16}$~', $oldName)) {
            remove_folder($old);
        }
    }
}

/**
 * The shell served now, as {"folder", "version", "before"}, or null; "before" is
 * the folder of the shell before it.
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
 * A file of the shell served now ('page.html', 'words.json'...), or null.
 */
function shell_part(array $config, string $part): ?string
{
    $current = current_shell($config);
    return $current === null ? null : shell_part_in($config, $current['folder'], $part);
}

/**
 * A file of the shell kept in `$folder`, or null.
 */
function shell_part_in(array $config, string $folder, string $part): ?string
{
    $file = shells_folder($config) . '/' . $folder . '/' . $part;
    return is_file($file) ? (string) file_get_contents($file) : null;
}

/**
 * One of the app's files, by path, as [body, type], or null: from the shell served
 * now, or else the one before, for a page loaded just as the new one came.
 */
function app_file(array $config, string $path): ?array
{
    $current = current_shell($config);
    if ($current === null || !preg_match(APP_FILE, $path, $match)) {
        return null;
    }
    foreach (array_filter([$current['folder'], $current['before'] ?? null], 'is_string') as $folder) {
        $listed = json_decode(shell_part_in($config, $folder, 'files.json') ?? '', true);
        $file = is_array($listed) ? ($listed[$path] ?? null) : null;
        $body = is_string($file) ? shell_part_in($config, $folder, 'files/' . $file) : null;
        if ($body !== null) {
            return [$body, APP_TYPES[$match[1]]];
        }
    }
    return null;
}

/**
 * The front door's words in `$language`: hearth's, over its own English.
 */
function door_words(array $config, string $language): array
{
    $sent = shell_part($config, 'words.json');
    $words = $sent === null ? [] : json_decode($sent, true);
    $said = is_array($words) ? ($words[$language] ?? $words[ENGLISH] ?? []) : [];
    return [...DOOR_WORDS, ...(is_array($said) ? $said : [])];
}

/**
 * How many notes or gifts a friend may leave a day, as the shell says; null before
 * there is one, so none is taken.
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
 * Why a painting cannot be taken, or null: it needs a number and a WebP as base64.
 */
function painting_problem(array $sent): ?string
{
    $number = $sent['number'] ?? null;
    if (!is_int($number) || !preg_match(WORK_NUMBER, (string) $number)) {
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

function keep_painting(array $config, array $sent): void
{
    keep_work($config, PAINTINGS, $sent['number'], base64_decode($sent['picture'], true));
}

/**
 * Why tunes cannot be taken, or null: a list, each a number and notes as JSON.
 */
function tunes_problem(array $sent): ?string
{
    $tunes = $sent['tunes'] ?? null;
    if (!is_array($tunes) || $tunes === [] || !array_is_list($tunes)) {
        return 'no tunes';
    }
    foreach ($tunes as $tune) {
        $number = is_array($tune) ? ($tune['number'] ?? null) : null;
        if (!is_int($number) || !preg_match(WORK_NUMBER, (string) $number)) {
            return 'no number';
        }
        if (!is_string($tune['tune'] ?? null) || !json_validate($tune['tune'])) {
            return 'not JSON';
        }
    }
    return null;
}

function keep_tunes(array $config, array $sent): void
{
    foreach ($sent['tunes'] as $tune) {
        keep_work($config, TUNES, $tune['number'], $tune['tune']);
    }
}

/**
 * Keep a painting or a tune (`$kind`) as sent, named from its number alone.
 */
function keep_work(array $config, array $kind, int $number, string $kept): void
{
    write_whole(works_folder($config, $kind) . '/' . $number . $kind['suffix'], $kept);
}

/**
 * The numbers of the paintings or tunes kept here, in order.
 *
 * @return list<int>
 */
function works_held(array $config, array $kind): array
{
    $folder = works_folder($config, $kind);
    if (!is_dir($folder)) {
        return [];
    }
    $held = [];
    foreach (scandir($folder) ?: [] as $name) {
        $number = substr($name, 0, -strlen($kind['suffix']));
        if (str_ends_with($name, $kind['suffix']) && preg_match(WORK_NUMBER, $number)) {
            $held[] = (int) $number;
        }
    }
    sort($held);
    return $held;
}

/**
 * The painting or tune (`$kind`) kept by `$number`, or null.
 */
function work_kept(array $config, array $kind, string $number): ?string
{
    if (!preg_match(WORK_NUMBER, $number)) {
        return null;
    }
    $file = works_folder($config, $kind) . '/' . $number . $kind['suffix'];
    if (!is_file($file)) {
        return null;
    }
    $kept = file_get_contents($file);
    return $kept === false ? null : $kept;
}

function works_folder(array $config, array $kind): string
{
    return $config['data'] . '/' . $kind['folder'];
}

/**
 * Write `$file` whole: beside it, then renamed over it. Makes its folder.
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
