<?php

declare(strict_types=1);

/*
 * The front door: the website anyone outside reaches, on a web host, so no one
 * ever reaches the machine hearth runs on. It serves the public view as hearth last
 * sent it (see from_hearth and sent): the app at each of the public pages, the
 * files it loads, and its data in each visitor's language (see language), which
 * the app asks for again every second or two. Until hearth has sent the app, its
 * pages say the town is opening soon. The language picker keeps a visitor's choice
 * in a cookie, as hearth's own does, and /health answers that it is up, with the
 * version deployed when the deploy command asks on the host (it writes VERSION
 * beside this file; see health). What comes in at
 * the door waits in a queue for hearth to fetch, do and answer (see store and
 * from_hearth): the owner's forms, and a friend's note (see forms). The owner and
 * invited friends log in with links of their own, and
 * out again (see signing_in). Whoever is logged in is served their own view, as
 * hearth sends it while they watch (see sent): the owner, every page as their own
 * page has it, with their own pages (see owner); a friend, Letters with the form to
 * write, and the town's cards. Nothing else is here.
 *
 * Every answer carries the same security headers as hearth's own pages: nothing
 * is loaded from anywhere else, and no other site may show these pages inside its
 * own. The app's pages may also run the app's own scripts, and those may ask the
 * front door itself for their data, and show its pictures, which are the resident's
 * paintings alone, as hearth sent them; nothing else. It is reached over HTTPS alone:
 * plain HTTP is sent there, and a browser that has come over HTTPS is told to come
 * only that way for a year (HSTS).
 */

namespace FrontDoor;

require_once __DIR__ . '/errors.php';
require_once __DIR__ . '/language.php';
require_once __DIR__ . '/sent.php';
require_once __DIR__ . '/store.php';
require_once __DIR__ . '/from_hearth.php';
require_once __DIR__ . '/signing_in.php';
require_once __DIR__ . '/forms.php';
require_once __DIR__ . '/owner.php';

// The public view's pages, all the app's, as hearth serves them, and the owner's
// own, served to the owner alone; where the language picker's links go; and the
// types of what is served.
const PUBLIC_PAGES = ['/', '/details', '/self', '/days', '/memories', '/letters', '/about'];
const OWNER_PAGES = ['/note', '/friends'];
const PICKER_PATH = '/language';
const HTML = 'text/html; charset=utf-8';
const TEXT = 'text/plain; charset=utf-8';
const JSON = 'application/json';

// The app's pages, as hearth's own app policy has it; and where a painting's picture
// is served, by its number (see sent).
const APP_POLICY = "default-src 'none'; style-src 'self'; script-src 'self'; "
    . "connect-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'";
const PAINTING_PATH = '~^/paintings/([1-9][0-9]{0,9})\.webp$~';
const WEBP = 'image/webp';
// Where the app asks for the Town page's panels, which carry the gift form.
const PANELS_PATH = '/api/town';

const SECURITY_HEADERS = [
    'Content-Security-Policy' => "default-src 'none'; form-action 'self'; frame-ancestors 'none'",
    'X-Content-Type-Options' => 'nosniff',
    'Referrer-Policy' => 'same-origin',
    'Cache-Control' => 'no-store',
];
// How long a browser is to come here only over HTTPS once it has been here that way
// (HSTS), in seconds: a year. For this site alone, not every site under its domain,
// which may have no HTTPS; and never preloaded into browsers.
const HTTPS_ONLY_FOR = 365 * 24 * 60 * 60;
// What a host may look like, as a request names it: a name, and maybe a port.
const HOST = '~^[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?$~';
// What the cookies' names begin with over HTTPS: browsers take a cookie so named
// only from this very site, sent only over HTTPS, for all of it, so no other site
// under the same domain can set one (see session_cookie_name, language_cookie).
const COOKIE_PREFIX = '__Host-';

// The pages the front door has of its own: the opening page, until hearth has sent
// the app, and the one for anything not found.
const OPENING_PAGE = <<<'HTML'
    <!doctype html>
    <html lang="en">
    <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="format-detection" content="telephone=no, email=no, address=no">
    <title>Opening soon</title>
    </head>
    <body>
    <main>
    <h1>Opening soon</h1>
    <p>A small town is opening here soon.</p>
    </main>
    </body>
    </html>

    HTML;

const NOT_FOUND_PAGE = <<<'HTML'
    <!doctype html>
    <html lang="en">
    <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Not here</title>
    </head>
    <body>
    <main>
    <h1>Not here</h1>
    <p>There is nothing here.</p>
    <p><a href="/">Back to the front door</a></p>
    </main>
    </body>
    </html>

    HTML;

/**
 * Answer the request being served, with the front door's settings in `$config`; or,
 * for one over plain HTTP, send it to HTTPS (see https_address).
 */
function serve(array $config): void
{
    // Plain HTTP is sent to HTTPS, but under PHP's own server, which runs the front
    // door on this machine and in the tests.
    if (!over_https() && PHP_SAPI !== 'cli-server') {
        $to = https_address($_SERVER['HTTP_HOST'] ?? null, $_SERVER['REQUEST_URI'] ?? '/');
        if ($to === null) {
            respond(400, TEXT, "Not here.\n");
            return;
        }
        respond(308, TEXT, '', ['Location' => $to]);
        return;
    }
    $method = $_SERVER['REQUEST_METHOD'] ?? 'GET';
    $path = parse_url($_SERVER['REQUEST_URI'] ?? '/', PHP_URL_PATH);
    // An address with no path that can be read (as "//") is nothing here.
    if (!is_string($path)) {
        respond(404, HTML, NOT_FOUND_PAGE);
        return;
    }
    if ($method === 'POST' && in_array($path, PUSH_PATHS, true)) {
        [$status, $answer] = take_push($config, $path);
        respond($status, JSON, json_encode($answer, JSON_THROW_ON_ERROR));
        return;
    }
    // The database cannot be opened just now (see store): say so, and nothing more.
    try {
        serve_asked($config, $method, $path);
    } catch (\RuntimeException) {
        respond(503, TEXT, "Not just now. Try again in a moment.\n");
    }
}

/**
 * Answer a request that is not one of hearth's: logging in or out, a form (see
 * forms), or looking, at what is there for whoever is logged in on the
 * device it comes from (see visitor): the owner's pages for the owner alone, and
 * each one's own view for them alone.
 */
function serve_asked(array $config, string $method, string $path): void
{
    if ($method === 'POST' && $path === WELCOME_PATH) {
        take_welcome($config);
        return;
    }
    if ($method === 'POST' && $path === LOG_OUT_PATH) {
        take_log_out($config);
        return;
    }
    if ($method === 'POST' && in_array($path, QUEUE_KINDS, true)) {
        take_form($config, $path);
        return;
    }
    if ($method !== 'GET' && $method !== 'HEAD') {
        respond(405, TEXT, "Only looking, for now.\n", ['Allow' => 'GET, HEAD']);
        return;
    }
    $headersOnly = $method === 'HEAD';
    $visitor = visitor($config);
    $owner = $visitor !== null && $visitor['owner'];
    $data = data_path($path);
    match (true) {
        in_array($path, pages_for($owner), true) => serve_app_page($config, $headersOnly),
        $path === '/health' => respond(200, TEXT, health($config, PHP_SAPI), [], $headersOnly),
        $path === PICKER_PATH => choose_language($owner, $headersOnly),
        $path === WELCOME_PATH => serve_welcome($config, $headersOnly),
        $path === HOW_PATH => serve_how($config, $headersOnly),
        $path === ME_PATH => serve_me($config, $headersOnly),
        $path === ANSWER_PATH => serve_answer($config, $visitor, $headersOnly),
        kept_as(SENT_DATA, $data) !== null
            || ($visitor !== null && kept_as(view_data($visitor['person']), $data) !== null)
            => serve_data($config, $data, $visitor, $headersOnly),
        preg_match(PAINTING_PATH, $path, $painting) === 1
            => serve_painting($config, $painting[1], $headersOnly),
        default => serve_shell_file($config, $path, $headersOnly),
    };
}

/**
 * The picture of the painting `$number`, as hearth sent it, to anyone, as the
 * public view's data is; or not here.
 */
function serve_painting(array $config, string $number, bool $headersOnly): void
{
    $picture = painting_picture($config, $number);
    if ($picture === null) {
        respond(404, HTML, NOT_FOUND_PAGE, [], $headersOnly);
        return;
    }
    respond(200, WEBP, $picture, [], $headersOnly);
}

/**
 * The app's pages there are for the owner (`$owner`), or for anyone else.
 */
function pages_for(bool $owner): array
{
    return $owner ? [...PUBLIC_PAGES, ...OWNER_PAGES] : PUBLIC_PAGES;
}

/**
 * The app's page, as hearth last sent it, or the opening page before it has.
 */
function serve_app_page(array $config, bool $headersOnly): void
{
    $page = shell_part($config, 'page.html');
    if ($page === null) {
        respond(200, HTML, OPENING_PAGE, [], $headersOnly);
        return;
    }
    respond(200, HTML, $page, ['Content-Security-Policy' => APP_POLICY], $headersOnly);
}

/**
 * The path the data asked for at `$path` is sent and kept by (see SENT_DATA): Its
 * days with today's thoughts open, when it asks for them; one of MONTH_PATHS with a
 * month of earlier letters open, when it names one (see is_month); or else the path
 * itself.
 */
function data_path(string $path): string
{
    $thoughts = $_GET['thoughts'] ?? null;
    if ($path === '/api/days' && $thoughts === '1') {
        return '/api/days?thoughts=1';
    }
    $month = $_GET['month'] ?? null;
    $asked = is_string($month) ? $path . '?month=' . $month : '';
    return is_month($asked) ? $asked : $path;
}

/**
 * The data last sent for `$path`, in the visitor's language, or, before any has
 * been, that there is nothing yet (the app keeps asking). For whoever is logged in
 * on this device (`$visitor`), their own view of it, if their view has it (see
 * view_data), a friend's Town page panels with their gift form marked (see
 * their_gift_form); and for the owner, their pages' data asked with a search or a
 * question queued for hearth (see take_owners_read). A month of earlier letters (see
 * is_month) is marked as wanted in the view it is asked in, so hearth makes and sends
 * it while it is (see want).
 */
function serve_data(array $config, string $path, ?array $visitor, bool $headersOnly): void
{
    $language = request_language();
    $page = explode('?', $path)[0];
    if ($visitor !== null && $visitor['owner'] && take_owners_read($config, $page, $language, $visitor, $headersOnly)) {
        return;
    }
    $theirs = $visitor !== null && kept_as(view_data($visitor['person']), $path) !== null;
    if (is_month($path)) {
        want(open_store($config), $theirs ? $visitor['person'] : ANYONE, $path);
    }
    $sent = sent_data($config, $language, $path, $theirs ? $visitor['person'] : null);
    if ($sent === null) {
        respond(503, JSON, '{"refused": ["Nothing here yet."]}', [], $headersOnly);
        return;
    }
    if ($theirs && !$visitor['owner'] && $path === PANELS_PATH) {
        $sent = their_gift_form($config, $visitor['person'], $language, $sent);
    }
    respond(200, JSON, $sent, [], $headersOnly);
}

/**
 * The stylesheet, the town's art and map, or one of the app's files, as hearth
 * last sent them; anything else is not here.
 */
function serve_shell_file(array $config, string $path, bool $headersOnly): void
{
    [$body, $type] = match ($path) {
        '/style.css' => [shell_part($config, 'style.css'), 'text/css; charset=utf-8'],
        '/api/town/art' => [shell_part($config, 'art.json'), JSON],
        '/api/town/map' => [shell_part($config, 'map.json'), JSON],
        default => app_file($config, $path) ?? [null, null],
    };
    if ($body === null) {
        respond(404, HTML, NOT_FOUND_PAGE, [], $headersOnly);
        return;
    }
    respond(200, $type, $body, [], $headersOnly);
}

/**
 * Keep the language chosen on the picker (see language_cookie), and send the
 * visitor back to the page they were on, if it is one of the public pages (or, for
 * the `$owner`, one of theirs), or else to the town.
 */
function choose_language(bool $owner, bool $headersOnly): void
{
    $choice = $_GET['to'] ?? '';
    if (!is_string($choice) || !in_array($choice, LANGUAGES, true)) {
        respond(400, TEXT, "There is no such language here.\n", [], $headersOnly);
        return;
    }
    $back = $_GET['back'] ?? '';
    respond(303, TEXT, '', [
        'Location' => is_string($back) && in_array($back, pages_for($owner), true) ? $back : '/',
        'Set-Cookie' => language_cookie($choice, $_SERVER['HTTP_ACCEPT_LANGUAGE'] ?? null, over_https()),
    ], $headersOnly);
}

/**
 * Whether this request came over HTTPS.
 */
function over_https(): bool
{
    return !empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off';
}

/**
 * Where a request that came over plain HTTP to `$host` (as it names the host), for
 * `$uri`, is sent instead: the same address over HTTPS; or null if the host is not
 * one this could be. The same way it was asked (308), so a form is sent again as it
 * was.
 */
function https_address(?string $host, string $uri): ?string
{
    if ($host === null || !preg_match(HOST, $host)) {
        return null;
    }
    return 'https://' . $host . (str_starts_with($uri, '/') ? $uri : '/');
}

/**
 * The security headers every answer carries (see SECURITY_HEADERS), and, over
 * HTTPS (`$https`), that browsers are to come here only that way for a while
 * (HTTPS_ONLY_FOR).
 */
function security_headers(bool $https): array
{
    if (!$https) {
        return SECURITY_HEADERS;
    }
    return [...SECURITY_HEADERS, 'Strict-Transport-Security' => 'max-age=' . HTTPS_ONLY_FOR];
}

/**
 * What /health answers: "ok" and, asked from the host's command line (`$sapi`, as
 * deploy asks it there), the version deployed; asked over the web, "ok" alone, as
 * no one outside needs to know which version runs.
 */
function health(array $config, string $sapi): string
{
    return $sapi === 'cli' ? 'ok ' . version($config) . "\n" : "ok\n";
}

/**
 * The version deployed, as the deploy command wrote it, or "not deployed" when
 * the code was never deployed (as when it runs in the tests).
 */
function version(array $config): string
{
    $file = $config['src'] . '/VERSION';
    if (!is_file($file)) {
        return 'not deployed';
    }
    return trim((string) file_get_contents($file));
}

/**
 * Send an answer: its status, its type, the security headers (see
 * security_headers) and any `$more` headers, and its body, unless only the headers
 * were asked for.
 */
function respond(int $status, string $type, string $body, array $more = [], bool $headersOnly = false): void
{
    http_response_code($status);
    // Which PHP it is, which a host may add, is no one's business.
    header_remove('X-Powered-By');
    header('Content-Type: ' . $type);
    foreach ([...security_headers(over_https()), ...$more] as $name => $value) {
        header($name . ': ' . $value);
    }
    if (!$headersOnly) {
        echo $body;
    }
}
