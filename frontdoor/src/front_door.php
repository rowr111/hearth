<?php

declare(strict_types=1);

/*
 * The front door: the website anyone outside reaches, on a web host, so no one
 * ever reaches the machine hearth runs on. It serves the public view as hearth last
 * sent it (see from_hearth and sent): the app at each of the public pages, the
 * files it loads, and its data in each visitor's language (see language), which
 * the app asks for again every second or two. Until hearth has sent the app, its
 * pages say the town is opening soon. The language picker keeps a visitor's choice
 * in a cookie, as hearth's own does, and /health answers with the version deployed
 * (see the deploy command, which writes VERSION beside this file). The owner's
 * pages are not here, nor anything else.
 *
 * Every answer carries the same security headers as hearth's own pages: nothing
 * is loaded from anywhere else, and no other site may show these pages inside its
 * own. The app's pages may also run the app's own scripts, and those may ask the
 * front door itself for their data; nothing else.
 */

namespace FrontDoor;

require_once __DIR__ . '/language.php';
require_once __DIR__ . '/sent.php';
require_once __DIR__ . '/from_hearth.php';

// The public view's pages, all the app's, as hearth serves them; where the
// language picker's links go; and the types of what is served.
const PUBLIC_PAGES = ['/', '/details', '/self', '/days', '/memories', '/letters'];
const PICKER_PATH = '/language';
const HTML = 'text/html; charset=utf-8';
const TEXT = 'text/plain; charset=utf-8';
const JSON = 'application/json';

// The app's pages, as hearth's own app policy has it.
const APP_POLICY = "default-src 'none'; style-src 'self'; script-src 'self'; "
    . "connect-src 'self'; form-action 'self'; frame-ancestors 'none'";

const SECURITY_HEADERS = [
    'Content-Security-Policy' => "default-src 'none'; form-action 'self'; frame-ancestors 'none'",
    'X-Content-Type-Options' => 'nosniff',
    'Referrer-Policy' => 'same-origin',
    'Cache-Control' => 'no-store',
];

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
 * Answer the request being served, with the front door's settings in `$config`.
 */
function serve(array $config): void
{
    $method = $_SERVER['REQUEST_METHOD'] ?? 'GET';
    $path = parse_url($_SERVER['REQUEST_URI'] ?? '/', PHP_URL_PATH);
    if ($method === 'POST' && in_array($path, PUSH_PATHS, true)) {
        [$status, $answer] = take_push($config, $path);
        respond($status, JSON, json_encode($answer, JSON_THROW_ON_ERROR));
        return;
    }
    if ($method !== 'GET' && $method !== 'HEAD') {
        respond(405, TEXT, "Only looking, for now.\n", ['Allow' => 'GET, HEAD']);
        return;
    }
    $headersOnly = $method === 'HEAD';
    $data = data_path($path);
    match (true) {
        in_array($path, PUBLIC_PAGES, true) => serve_app_page($config, $headersOnly),
        $path === '/health' => respond(200, TEXT, 'ok ' . version($config) . "\n", [], $headersOnly),
        $path === PICKER_PATH => choose_language($headersOnly),
        array_key_exists($data, SENT_DATA) => serve_data($config, $data, $headersOnly),
        default => serve_shell_file($config, $path, $headersOnly),
    };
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
 * days with today's thoughts open, when it asks for them, or else the path itself.
 */
function data_path(string $path): string
{
    $thoughts = $_GET['thoughts'] ?? null;
    return $path === '/api/days' && $thoughts === '1' ? '/api/days?thoughts=1' : $path;
}

/**
 * The data last sent for `$path`, in the visitor's language, or, before any has
 * been, that there is nothing yet (the app keeps asking).
 */
function serve_data(array $config, string $path, bool $headersOnly): void
{
    $language = chosen_language($_SERVER['HTTP_COOKIE'] ?? null, $_SERVER['HTTP_ACCEPT_LANGUAGE'] ?? null);
    $sent = sent_data($config, $language, $path);
    if ($sent === null) {
        respond(503, JSON, '{"refused": ["Nothing here yet."]}', [], $headersOnly);
        return;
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
 * visitor back to the page they were on, if it is one of the public pages, or else
 * to the town.
 */
function choose_language(bool $headersOnly): void
{
    $choice = $_GET['to'] ?? '';
    if (!is_string($choice) || !in_array($choice, LANGUAGES, true)) {
        respond(400, TEXT, "There is no such language here.\n", [], $headersOnly);
        return;
    }
    $back = $_GET['back'] ?? '';
    $secure = !empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off';
    respond(303, TEXT, '', [
        'Location' => is_string($back) && in_array($back, PUBLIC_PAGES, true) ? $back : '/',
        'Set-Cookie' => language_cookie($choice, $_SERVER['HTTP_ACCEPT_LANGUAGE'] ?? null, $secure),
    ], $headersOnly);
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
 * Send an answer: its status, its type, the security headers and any `$more`
 * headers, and its body, unless only the headers were asked for.
 */
function respond(int $status, string $type, string $body, array $more = [], bool $headersOnly = false): void
{
    http_response_code($status);
    header('Content-Type: ' . $type);
    foreach ([...SECURITY_HEADERS, ...$more] as $name => $value) {
        header($name . ': ' . $value);
    }
    if (!$headersOnly) {
        echo $body;
    }
}
