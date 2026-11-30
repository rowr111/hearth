<?php

declare(strict_types=1);

/*
 * The front door: the website anyone outside reaches, on a web host, so no one
 * ever reaches the machine hearth runs on. For now it only says the town is
 * opening soon, and answers /health with the version deployed (see the deploy
 * command, which writes VERSION beside this file).
 *
 * Every answer carries the same security headers as hearth's own pages: nothing
 * is loaded from anywhere else, and no other site may show these pages inside its
 * own.
 */

namespace FrontDoor;

const SECURITY_HEADERS = [
    'Content-Security-Policy' => "default-src 'none'; form-action 'self'; frame-ancestors 'none'",
    'X-Content-Type-Options' => 'nosniff',
    'Referrer-Policy' => 'same-origin',
    'Cache-Control' => 'no-store',
];

// The pages that are always there. Anything else is not found.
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
    if ($method !== 'GET' && $method !== 'HEAD') {
        respond(405, 'text/plain; charset=utf-8', "Only looking, for now.\n", ['Allow' => 'GET, HEAD']);
        return;
    }
    $headersOnly = $method === 'HEAD';
    $html = 'text/html; charset=utf-8';
    match ($path) {
        '/' => respond(200, $html, OPENING_PAGE, [], $headersOnly),
        '/health' => respond(200, 'text/plain; charset=utf-8', 'ok ' . version($config) . "\n", [], $headersOnly),
        default => respond(404, $html, NOT_FOUND_PAGE, [], $headersOnly),
    };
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
