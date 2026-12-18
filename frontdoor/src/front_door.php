<?php

declare(strict_types=1);

/*
 * The front door: the website outsiders reach, so no one reaches hearth's machine.
 * It serves what hearth last sent, in each visitor's language; queues the owner's
 * forms and friends' notes and gifts for hearth; and logs the owner and friends in
 * with links of their own, serving each their own view while they watch.
 *
 * Every answer carries hearth's own security headers, and it is reached over HTTPS
 * alone (HSTS for a year).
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

// The public pages, the owner's own, the language picker's path, and the types
// served.
const PUBLIC_PAGES = ['/', '/details', '/self', '/days', '/memories', '/letters', '/about'];
const OWNER_PAGES = ['/note', '/friends'];
const PICKER_PATH = '/language';
const HTML = 'text/html; charset=utf-8';
const TEXT = 'text/plain; charset=utf-8';
const JSON = 'application/json';

// The app's pages' policy, as hearth's; and where paintings and tunes are served.
const APP_POLICY = "default-src 'none'; style-src 'self'; script-src 'self'; "
    . "connect-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'";
const PAINTING_PATH = '~^/paintings/([1-9][0-9]{0,9})\.webp$~';
const TUNE_PATH = '~^/tunes/([1-9][0-9]{0,9})\.json$~';
const WEBP = 'image/webp';
// Where the app asks for the Town page's panels, which carry the gift form.
const PANELS_PATH = '/api/town';

// How long a browser may keep an answer (Cache-Control): pages and data never; the
// app's files, named by their content, for a year; the rest kept but checked each
// time against its ETag.
const NEVER_KEPT = 'no-store';
const KEPT_A_YEAR = 'public, max-age=31536000, immutable';
const CHECKED_EACH_TIME = 'no-cache';
// A text answer this big or bigger is gzipped for a browser that takes gzip.
const GZIP_FROM_BYTES = 1024;

const SECURITY_HEADERS = [
    'Content-Security-Policy' => "default-src 'none'; form-action 'self'; frame-ancestors 'none'",
    'X-Content-Type-Options' => 'nosniff',
    'Referrer-Policy' => 'same-origin',
    'Cache-Control' => NEVER_KEPT,
];
// HSTS for a year, for this site alone (not its whole domain), never preloaded.
const HTTPS_ONLY_FOR = 365 * 24 * 60 * 60;
// What a host may look like, as a request names it: a name, and maybe a port.
const HOST = '~^[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?$~';
// The cookies' prefix over HTTPS, so no other site under the domain can set one.
const COOKIE_PREFIX = '__Host-';

// The front door's own pages: before hearth sends the app, and not found.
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
 * Answer the request, or send plain HTTP to HTTPS.
 */
function serve(array $config): void
{
    // Not under PHP's own server, which runs it locally and in the tests.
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
    // The database cannot be opened just now: say so, and nothing more.
    try {
        serve_asked($config, $method, $path);
    } catch (\RuntimeException) {
        respond(503, TEXT, "Not just now. Try again in a moment.\n");
    }
}

/**
 * Answer a visitor's request: logging in or out, a form, or a page or its data, as
 * the one logged in on that device may see it.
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
            => serve_work(work_kept($config, PAINTINGS, $painting[1]), WEBP, $headersOnly),
        preg_match(TUNE_PATH, $path, $tune) === 1
            => serve_work(work_kept($config, TUNES, $tune[1]), JSON, $headersOnly),
        default => serve_shell_file($config, $path, $headersOnly),
    };
}

/**
 * A painting or a tune as hearth sent it, to anyone; or not found.
 */
function serve_work(?string $kept, string $type, bool $headersOnly): void
{
    if ($kept === null) {
        respond(404, HTML, NOT_FOUND_PAGE, [], $headersOnly);
        return;
    }
    respond_tagged($type, $kept, CHECKED_EACH_TIME, $headersOnly);
}

/**
 * The app's pages there are for the owner (`$owner`), or for anyone else.
 */
function pages_for(bool $owner): array
{
    return $owner ? [...PUBLIC_PAGES, ...OWNER_PAGES] : PUBLIC_PAGES;
}

/**
 * The app's page as hearth last sent it, a <meta name="hearth-version"> naming its
 * shell's version added; or the opening page before hearth has sent one.
 */
function serve_app_page(array $config, bool $headersOnly): void
{
    $current = current_shell($config);
    $page = $current === null ? null : shell_part_in($config, $current['folder'], 'page.html');
    if ($page === null) {
        respond(200, HTML, OPENING_PAGE, [], $headersOnly);
        return;
    }
    $head = strpos($page, '</head>');
    if ($head !== false) {
        $version = htmlspecialchars((string) $current['version']);
        $page = substr_replace($page, '<meta name="hearth-version" content="' . $version . '">', $head, 0);
    }
    respond(200, HTML, $page, ['Content-Security-Policy' => APP_POLICY], $headersOnly);
}

/**
 * The path the data at `$path` is kept by, with its query when it is one kept
 * apart (today's thoughts, or ASKED_DATA's).
 */
function data_path(string $path): string
{
    $thoughts = $_GET['thoughts'] ?? null;
    if ($path === '/api/days' && $thoughts === '1') {
        return '/api/days?thoughts=1';
    }
    $question = ASKED_DATA[$path]['question'] ?? null;
    $answer = $question === null ? null : ($_GET[$question] ?? null);
    $asked = is_string($answer) ? $path . '?' . $question . '=' . $answer : '';
    return asked_data($asked) !== null ? $asked : $path;
}

/**
 * The data last sent for `$path` in the visitor's language: from their own view if
 * it has it fresh, or however old while hearth is away, else the public view's; 503
 * until there is some. Data asked with something open is marked wanted, so hearth
 * sends it; the owner's searches go to hearth's queue.
 */
function serve_data(array $config, string $path, ?array $visitor, bool $headersOnly): void
{
    $language = request_language();
    $page = explode('?', $path)[0];
    if ($visitor !== null && $visitor['owner'] && take_owners_read($config, $page, $language, $visitor, $headersOnly)) {
        return;
    }
    $theirs = $visitor !== null && kept_as(view_data($visitor['person']), $path) !== null;
    if (asked_data($path) !== null) {
        want(open_store($config), $theirs ? $visitor['person'] : ANYONE, $path);
    }
    $away = hearth_away($config);
    $sent = $theirs ? sent_data($config, $language, $path, $visitor['person'], $away) : null;
    $own = $sent !== null;
    $sent ??= sent_data($config, $language, $path, null, $away);
    if ($sent === null) {
        respond(503, JSON, '{"refused": ["Nothing here yet."]}', [], $headersOnly);
        return;
    }
    if ($own && !$visitor['owner'] && $path === PANELS_PATH) {
        $sent = their_gift_form($config, $visitor['person'], $language, $sent);
    }
    respond_tagged(JSON, $sent, NEVER_KEPT, $headersOnly);
}

/**
 * A file of the shell as hearth last sent it, or not found.
 */
function serve_shell_file(array $config, string $path, bool $headersOnly): void
{
    [$body, $type, $cache] = match ($path) {
        '/style.css' => [shell_part($config, 'style.css'), 'text/css; charset=utf-8', CHECKED_EACH_TIME],
        '/api/town/art' => [shell_part($config, 'art.json'), JSON, CHECKED_EACH_TIME],
        '/api/town/map' => [shell_part($config, 'map.json'), JSON, CHECKED_EACH_TIME],
        default => [...(app_file($config, $path) ?? [null, null]), KEPT_A_YEAR],
    };
    if ($body === null) {
        respond(404, HTML, NOT_FOUND_PAGE, [], $headersOnly);
        return;
    }
    respond_tagged($type, $body, $cache, $headersOnly);
}

/**
 * Keep the picker's choice and send the visitor back to their page, or the town.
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
        'Location' => is_string($back) ? going_back($back, pages_for($owner)) : '/',
        'Set-Cookie' => language_cookie($choice, $_SERVER['HTTP_ACCEPT_LANGUAGE'] ?? null, over_https()),
    ], $headersOnly);
}

/**
 * Where the picker sends the visitor back to: `$back`'s page, if it is one of
 * `$pages` on this site, with its query made again from its parts, so only a query
 * goes into the header; or else the town.
 */
function going_back(string $back, array $pages): string
{
    $parts = parse_url($back);
    if (
        $parts === false
        || isset($parts['scheme'])
        || isset($parts['host'])
        || !in_array($parts['path'] ?? '', $pages, true)
    ) {
        return '/';
    }
    parse_str($parts['query'] ?? '', $query);
    $again = http_build_query($query, '', '&', PHP_QUERY_RFC3986);
    return $parts['path'] . ($again === '' ? '' : '?' . $again);
}

/**
 * Whether this request came over HTTPS.
 */
function over_https(): bool
{
    return !empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off';
}

/**
 * The HTTPS address for a plain HTTP request, or null for a host this cannot be.
 */
function https_address(?string $host, string $uri): ?string
{
    if ($host === null || !preg_match(HOST, $host)) {
        return null;
    }
    return 'https://' . $host . (str_starts_with($uri, '/') ? $uri : '/');
}

/**
 * The security headers every answer carries, with HSTS over HTTPS.
 */
function security_headers(bool $https): array
{
    if (!$https) {
        return SECURITY_HEADERS;
    }
    return [...SECURITY_HEADERS, 'Strict-Transport-Security' => 'max-age=' . HTTPS_ONLY_FOR];
}

/**
 * What /health answers: "ok", with the version only on the host's command line.
 */
function health(array $config, string $sapi): string
{
    return $sapi === 'cli' ? 'ok ' . version($config) . "\n" : "ok\n";
}

/**
 * The version deployed, or "not deployed" (as in the tests).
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
 * Send an answer with the security headers, and its body unless only the headers
 * were asked for. Text (all but a painting) is gzipped from GZIP_FROM_BYTES for a
 * browser that takes it, so the host's own compression steps aside.
 */
function respond(int $status, string $type, string $body, array $more = [], bool $headersOnly = false): void
{
    http_response_code($status);
    // Which PHP it is, which a host may add, is no one's business.
    header_remove('X-Powered-By');
    header('Content-Type: ' . $type);
    $text = $type !== WEBP;
    $zipped = $text && strlen($body) >= GZIP_FROM_BYTES && takes_gzip();
    $headers = [...security_headers(over_https()), ...$more];
    if ($text) {
        $headers['Vary'] = 'Accept-Encoding';
    }
    if ($zipped) {
        $headers['Content-Encoding'] = 'gzip';
    }
    foreach ($headers as $name => $value) {
        header($name . ': ' . $value);
    }
    if (!$headersOnly) {
        echo $zipped ? gzencode($body, 6) : $body;
    }
}

/**
 * Answer `$body` with an ETag of its content, kept as `$cache` says (a
 * Cache-Control value); or 304, with no body, if the browser has it already.
 */
function respond_tagged(string $type, string $body, string $cache, bool $headersOnly): void
{
    $tag = 'W/"' . hash('xxh128', $body) . '"';
    $more = ['Cache-Control' => $cache, 'ETag' => $tag];
    if (has_already($tag)) {
        respond(304, $type, '', $more, true);
        return;
    }
    respond(200, $type, $body, $more, $headersOnly);
}

/**
 * Whether the browser's If-None-Match header names `$tag`, compared as a weak tag.
 */
function has_already(string $tag): bool
{
    $bare = substr($tag, 2);
    foreach (explode(',', (string) ($_SERVER['HTTP_IF_NONE_MATCH'] ?? '')) as $named) {
        $named = trim($named);
        if ($named === '*' || $named === $tag || $named === $bare) {
            return true;
        }
    }
    return false;
}

/**
 * Whether the browser's Accept-Encoding header takes gzip (not at q=0).
 */
function takes_gzip(): bool
{
    foreach (explode(',', (string) ($_SERVER['HTTP_ACCEPT_ENCODING'] ?? '')) as $part) {
        $pieces = array_map('trim', explode(';', $part));
        if (strtolower($pieces[0]) !== 'gzip') {
            continue;
        }
        foreach (array_slice($pieces, 1) as $piece) {
            if (preg_match('~^q=([0-9.]+)$~i', $piece, $q) && (float) $q[1] <= 0) {
                return false;
            }
        }
        return true;
    }
    return false;
}
