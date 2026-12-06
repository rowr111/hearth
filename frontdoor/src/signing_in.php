<?php

declare(strict_types=1);

/*
 * Logging in at the front door. Whoever may log in has a link of their own: the
 * owner's, made on the front door's machine (see owner_link.php), and each friend's,
 * made by the owner. A link carries a long random token, and only its hash is kept,
 * so the database never holds a working link. Opening one shows who it is for and a
 * button to log in on that device; only the button does anything, so a link opened
 * only to show a preview, as mail and chat apps do, uses nothing up. Each device
 * logged in gets a cookie with a token of its own (only its hash kept), for a year,
 * sent back only to the front door and never shown to its scripts. A link logs in on
 * so many devices, each counted for good, even once it logs out. A link revoked
 * stops at once, with every device it logged in. Logging in is limited, so many
 * tries with a link from one network address in a few minutes (see may_try);
 * logging out never is.
 *
 * Every page here says what it does in the visitor's language (see door_words), and
 * how logging in works is told on a page of its own (HOW_PATH). /api/me tells the app
 * who is logged in on this device, to show at the top right of every page.
 */

namespace FrontDoor;

// Where a link opens, where a device logs out, where how it works is told, and where
// the app asks who is logged in.
const WELCOME_PATH = '/welcome';
const LOG_OUT_PATH = '/logout';
const HOW_PATH = '/logging-in';
const ME_PATH = '/api/me';
// The cookie a device is logged in by, and how long it is kept, in seconds.
const SESSION_COOKIE = 'hearth_session';
const SESSION_KEPT_FOR = 365 * 24 * 60 * 60;
// How many devices a friend's link may log in on, and the owner's: few, as a link
// is in its address, and so in browser history and the host's logs, and works on
// whatever devices are left (a phone and a computer; another means a new link).
const FRIEND_DEVICES = 3;
const OWNER_DEVICES = 2;
// What a link's token, and a device's, look like.
const TOKEN = '~^[0-9a-f]{64}$~';
// How often a device is marked as seen, at most, in milliseconds; and how long after
// one of the owner's devices was last seen the owner counts as watching (a little
// over that, so it stays so while they are).
const SEEN_EVERY_MS = 60 * 1000;
const WATCHING_FOR_MS = 90 * 1000;

// The front door's own pages here, shown with the stylesheet and nothing else.
const DOOR_PAGE = <<<'HTML'
    <!doctype html>
    <html lang="{lang}">
    <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="format-detection" content="telephone=no, email=no, address=no">
    <title>{title}</title>
    <link rel="stylesheet" href="/style.css">
    </head>
    <body>
    <main>
    <section class="door">
    <h1>{title}</h1>
    {body}
    </section>
    </main>
    </body>
    </html>

    HTML;
const DOOR_PAGE_POLICY = "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'";

// --- Links and devices ------------------------------------------------------------

/**
 * A new token, for a link or a device.
 */
function make_token(): string
{
    return bin2hex(random_bytes(32));
}

function token_hash(string $token): string
{
    return hash('sha256', $token);
}

/**
 * Make a link for `$person` (OWNER, or a friend by their id) named `$name` (none for
 * the owner, named by hearth's words), to log in on `$devices` devices: its token,
 * which is not kept.
 */
function make_invite(\PDO $store, string $person, ?string $name, int $devices): string
{
    $token = make_token();
    $store->prepare(
        'INSERT INTO invites (person, name, token_hash, devices, made_at) VALUES (?, ?, ?, ?, ?)'
    )->execute([$person, $name, token_hash($token), $devices, now_ms()]);
    return $token;
}

/**
 * Make the owner's link anew: every link the owner had stops, and every device it
 * logged in is logged out. Its token.
 */
function make_owner_link(\PDO $store): string
{
    return whole($store, function () use ($store): string {
        revoke_person($store, OWNER);
        return make_invite($store, OWNER, null, OWNER_DEVICES);
    });
}

/**
 * Stop every link `$person` has, and log out every device they logged in on.
 */
function revoke_person(\PDO $store, string $person): void
{
    whole($store, function () use ($store, $person): void {
        $now = now_ms();
        $store->prepare(
            'UPDATE sessions SET ended_at = ? WHERE ended_at IS NULL '
            . 'AND invite IN (SELECT id FROM invites WHERE person = ?)'
        )->execute([$now, $person]);
        $store->prepare(
            'UPDATE invites SET revoked_at = ? WHERE person = ? AND revoked_at IS NULL'
        )->execute([$now, $person]);
    });
}

/**
 * Stop the links `$person` has, as a new one takes their place: they no longer log
 * anything in, but every device they logged in stays so (see revoke_person, which
 * logs those out too), unless `$logOut`, when those are logged out as well, as for
 * a link that may have got into other hands.
 */
function replace_links(\PDO $store, string $person, bool $logOut = false): void
{
    whole($store, function () use ($store, $person, $logOut): void {
        $now = now_ms();
        if ($logOut) {
            $store->prepare(
                'UPDATE sessions SET ended_at = ? WHERE ended_at IS NULL '
                . 'AND invite IN (SELECT id FROM invites WHERE person = ?)'
            )->execute([$now, $person]);
        }
        $store->prepare(
            'UPDATE invites SET replaced_at = ? WHERE person = ? AND revoked_at IS NULL AND replaced_at IS NULL'
        )->execute([$now, $person]);
    });
}

/**
 * The link with the token `$token`, if it still works (not revoked, nor replaced
 * by a new one): its id, who it is for and their name, how many devices it may log
 * in on, and how many it has; or null.
 */
function invite_for(\PDO $store, string $token): ?array
{
    if (!preg_match(TOKEN, $token)) {
        return null;
    }
    $found = $store->prepare(
        'SELECT id, person, name, devices, '
        . '(SELECT COUNT(*) FROM sessions WHERE sessions.invite = invites.id) AS used '
        . 'FROM invites WHERE token_hash = ? AND revoked_at IS NULL AND replaced_at IS NULL'
    );
    $found->execute([token_hash($token)]);
    $invite = $found->fetch();
    return $invite === false ? null : $invite;
}

/**
 * Log in a new device with the link `$token`: ['device' => its own token, for its
 * cookie], or ['refused' => why]: 'gone' for a link that does not work, 'used_up'
 * for one that has logged in on as many devices as it may.
 */
function log_in(\PDO $store, string $token): array
{
    return whole($store, function () use ($store, $token): array {
        $invite = invite_for($store, $token);
        if ($invite === null) {
            return ['refused' => 'gone'];
        }
        if ((int) $invite['used'] >= (int) $invite['devices']) {
            return ['refused' => 'used_up'];
        }
        $device = make_token();
        $now = now_ms();
        $store->prepare(
            'INSERT INTO sessions (token_hash, invite, made_at, seen_at) VALUES (?, ?, ?, ?)'
        )->execute([token_hash($device), $invite['id'], $now, $now]);
        return ['device' => $device];
    });
}

/**
 * Who is logged in on the device whose token is `$device`: their person, their name
 * (none for the owner), whether they are the owner, and the device's token's hash
 * (what the queue knows it by); or null for no one, and for a session a year old,
 * which then ends. The device is marked as seen, at most every SEEN_EVERY_MS.
 */
function logged_in(\PDO $store, string $device): ?array
{
    if (!preg_match(TOKEN, $device)) {
        return null;
    }
    $found = $store->prepare(
        'SELECT sessions.id, sessions.made_at, sessions.seen_at, invites.person, invites.name '
        . 'FROM sessions JOIN invites ON invites.id = sessions.invite '
        . 'WHERE sessions.token_hash = ? AND sessions.ended_at IS NULL '
        . 'AND invites.revoked_at IS NULL'
    );
    $found->execute([token_hash($device)]);
    $session = $found->fetch();
    if ($session === false) {
        return null;
    }
    $now = now_ms();
    // A year on, it ends, as its cookie would in the browser: a cookie copied
    // elsewhere logs in no longer than the device it came from.
    if ($now - (int) $session['made_at'] >= SESSION_KEPT_FOR * 1000) {
        $store->prepare('UPDATE sessions SET ended_at = ? WHERE id = ?')
            ->execute([$now, $session['id']]);
        return null;
    }
    if ($now - (int) $session['seen_at'] >= SEEN_EVERY_MS) {
        $store->prepare('UPDATE sessions SET seen_at = ? WHERE id = ?')
            ->execute([$now, $session['id']]);
    }
    return [
        'person' => $session['person'],
        'name' => $session['name'],
        'owner' => $session['person'] === OWNER,
        'device' => token_hash($device),
    ];
}

/**
 * Who is watching: the owner and each friend one of whose devices, logged in, was
 * seen in the last WATCHING_FOR_MS, each once, by who they are (OWNER, or a friend's
 * id). Hearth sends each their view only while they are.
 */
function watching(\PDO $store): array
{
    $seen = $store->prepare(
        'SELECT DISTINCT invites.person FROM sessions JOIN invites ON invites.id = sessions.invite '
        . 'WHERE invites.revoked_at IS NULL AND sessions.ended_at IS NULL AND sessions.seen_at >= ? '
        . 'ORDER BY invites.person'
    );
    $seen->execute([now_ms() - WATCHING_FOR_MS]);
    return $seen->fetchAll(\PDO::FETCH_COLUMN);
}

/**
 * Log out the device whose token is `$device`.
 */
function log_out(\PDO $store, string $device): void
{
    $store->prepare('UPDATE sessions SET ended_at = ? WHERE token_hash = ? AND ended_at IS NULL')
        ->execute([now_ms(), token_hash($device)]);
}

// --- What a request brings ----------------------------------------------------------

/**
 * The token of the device this request comes from, by its cookie, or null.
 */
function device_token(): ?string
{
    $device = $_COOKIE[session_cookie_name()] ?? null;
    return is_string($device) && preg_match(TOKEN, $device) ? $device : null;
}

/**
 * Who is logged in on the device this request comes from (see logged_in), or null;
 * the database is opened only for a request with a device's cookie.
 */
function visitor(array $config): ?array
{
    $device = device_token();
    return $device === null ? null : logged_in(open_store($config), $device);
}

/**
 * The Set-Cookie header that keeps a device logged in by `$device` for `$age`
 * seconds (0 forgets it), sent back only over HTTPS when the page came that way.
 */
function session_cookie(string $device, int $age): string
{
    return session_cookie_name() . '=' . $device . '; Max-Age=' . $age
        . '; Path=/; SameSite=Lax; HttpOnly' . (over_https() ? '; Secure' : '');
}

/**
 * What the cookie a device is logged in by is called: over HTTPS, with the __Host-
 * prefix, which browsers take only from this very site, sent only over HTTPS, for
 * all of it (so no other site under the same domain can set one); over plain HTTP,
 * as on the owner's own machine, as it is.
 */
function session_cookie_name(): string
{
    return over_https() ? COOKIE_PREFIX . SESSION_COOKIE : SESSION_COOKIE;
}

/**
 * Whether the device this request comes from may try something limited just now
 * (logging in with a link, or a friend's form), counted by its network address,
 * scrambled (see tried, and address_key).
 */
function may_try(array $config): bool
{
    $address = (string) ($_SERVER['REMOTE_ADDR'] ?? '');
    return tried(open_store($config), address_key($config, $address, now_ms()));
}

/**
 * The network address `$address`, scrambled, as the store keeps it for a while (see
 * tried) at `$at` (milliseconds since 1970): HMAC-SHA256 of it with a key made from
 * the front door's secret and that day's date (UTC), so the store alone cannot be
 * read back to an address, and an address is not the same on another day. An IPv6
 * address counts by its first 64 bits, as one home or phone has them all; an IPv4
 * address written as IPv6 counts as itself.
 */
function address_key(array $config, string $address, int $at): string
{
    $packed = @inet_pton($address);
    if ($packed === false) {
        $packed = $address;
    } elseif (strlen($packed) === 16 && str_starts_with($packed, str_repeat("\0", 10) . "\xff\xff")) {
        $packed = substr($packed, 12);
    } elseif (strlen($packed) === 16) {
        $packed = substr($packed, 0, 8);
    }
    $day = gmdate('Y-m-d', intdiv($at, 1000));
    $key = hash_hmac('sha256', 'tries ' . $day, (string) ($config['secret'] ?? ''), true);
    return hash_hmac('sha256', $packed, $key);
}

/**
 * Whether this request was sent from one of the front door's own pages: the address
 * it says it came from is the front door's own, and, where the browser says where it
 * was sent from (Sec-Fetch-Site, as current browsers do), it was this very site. A
 * form sent from any other site is not.
 */
function from_here(): bool
{
    $site = $_SERVER['HTTP_SEC_FETCH_SITE'] ?? null;
    if ($site !== null && $site !== 'same-origin') {
        return false;
    }
    $origin = $_SERVER['HTTP_ORIGIN'] ?? null;
    $address = own_address();
    return is_string($origin) && $address !== null && $origin === $address;
}

/**
 * The front door's own address, as this request was sent to it, such as
 * https://example.org; or null if the request does not say.
 */
function own_address(): ?string
{
    $host = $_SERVER['HTTP_HOST'] ?? null;
    return is_string($host) ? (over_https() ? 'https://' : 'http://') . $host : null;
}

// --- The pages ----------------------------------------------------------------------

/**
 * The page a link opens: who it is for, and a button to log in on this device; or,
 * for a link that does not work, why not.
 */
function serve_welcome(array $config, bool $headersOnly): void
{
    $words = visitor_words($config);
    $token = $_GET['invite'] ?? '';
    $invite = is_string($token) ? invite_for(open_store($config), $token) : null;
    if ($invite === null) {
        serve_refusal($words, 404, 'link_gone', $headersOnly);
        return;
    }
    if ((int) $invite['used'] >= (int) $invite['devices']) {
        serve_refusal($words, 403, 'link_used_up', $headersOnly);
        return;
    }
    $name = $invite['name'] ?? $words['owner'];
    $body = '<p>' . say($words, 'welcome', ['name' => $name]) . '</p>'
        . '<p>' . say($words, 'welcome_explain') . '</p>'
        . '<form method="post" action="' . WELCOME_PATH . '">'
        . '<input type="hidden" name="invite" value="' . escaped($token) . '">'
        . '<button type="submit">' . say($words, 'log_in') . '</button>'
        . '</form>'
        // With the link's token, so that page can lead back here (see serve_how).
        . '<p><a href="' . with_invite(HOW_PATH, $token) . '">' . say($words, 'how_title') . '</a></p>'
        // Watching needs no logging in, and going there this way uses nothing up.
        . '<p><a href="/">' . say($words, 'continue_without') . '</a></p>';
    serve_door_page($words, 200, say($words, 'welcome_title'), $body, $headersOnly);
}

/**
 * Log this device in with the link sent from its page (see serve_welcome), keep it
 * logged in by its cookie, and go to the town; or say why it cannot.
 */
function take_welcome(array $config): void
{
    $words = visitor_words($config);
    if (!from_here()) {
        respond(403, TEXT, "Not from here.\n");
        return;
    }
    $token = $_POST['invite'] ?? '';
    $token = is_string($token) ? $token : '';
    // Only a link as links are is a try: what could never be one is gone at once,
    // and uses up no one's tries.
    if (!preg_match(TOKEN, $token)) {
        serve_refusal($words, 404, 'link_gone', false);
        return;
    }
    if (!may_try($config)) {
        serve_refusal($words, 429, 'too_often', false);
        return;
    }
    $done = log_in(open_store($config), $token);
    if (isset($done['refused'])) {
        $gone = $done['refused'] === 'gone';
        serve_refusal($words, $gone ? 404 : 403, $gone ? 'link_gone' : 'link_used_up', false);
        return;
    }
    respond(303, TEXT, '', [
        'Location' => '/',
        'Set-Cookie' => session_cookie($done['device'], SESSION_KEPT_FOR),
    ]);
}

/**
 * Log this device out, forget its cookie, and go to the town.
 */
function take_log_out(array $config): void
{
    if (!from_here()) {
        respond(403, TEXT, "Not from here.\n");
        return;
    }
    // Never limited: logging out only ends what was begun, and must always work.
    $device = device_token();
    if ($device !== null) {
        log_out(open_store($config), $device);
    }
    respond(303, TEXT, '', ['Location' => '/', 'Set-Cookie' => session_cookie('', 0)]);
}

/**
 * The page on how logging in works, in the visitor's language. Come from a link's
 * page (?invite=, see serve_welcome), while that link still logs in, it leads back
 * there, before the town.
 */
function serve_how(array $config, bool $headersOnly): void
{
    $words = visitor_words($config);
    $body = '';
    foreach (['how_watching', 'how_link', 'how_devices', 'how_cookie', 'how_kept', 'how_tries', 'how_log_out', 'how_new_link', 'how_public', 'how_gifts'] as $key) {
        $body .= '<p>' . say($words, $key) . '</p>';
    }
    $token = $_GET['invite'] ?? null;
    $invite = is_string($token) ? invite_for(open_store($config), $token) : null;
    if ($invite !== null && (int) $invite['used'] < (int) $invite['devices']) {
        $body .= '<p><a href="' . with_invite(WELCOME_PATH, $token) . '">'
            . say($words, 'back_to_log_in') . '</a></p>';
    }
    $body .= '<p><a href="/">' . say($words, 'to_town') . '</a></p>';
    serve_door_page($words, 200, say($words, 'how_title'), $body, $headersOnly);
}

/**
 * Who is logged in on this device, for the app's top right corner: their name, with
 * the words to log out and to read how logging in works; or no one, with the words
 * to read how logging in works all the same, so the app knows the page is here (the
 * About page points friends to it).
 */
function serve_me(array $config, bool $headersOnly): void
{
    $visitor = visitor($config);
    $words = visitor_words($config);
    if ($visitor === null) {
        $me = ['name' => null, 'how' => $words['how_title']];
        respond(200, JSON, json_encode($me, JSON_THROW_ON_ERROR), [], $headersOnly);
        return;
    }
    $me = [
        'name' => $visitor['name'] ?? $words['owner'],
        'logOut' => $words['log_out'],
        'how' => $words['how_title'],
    ];
    respond(200, JSON, json_encode($me, JSON_THROW_ON_ERROR), [], $headersOnly);
}

/**
 * Why a link cannot be used, or why the door will not try just now (the words at
 * `$key`), with a way to the town.
 */
function serve_refusal(array $words, int $status, string $key, bool $headersOnly): void
{
    $body = '<p>' . say($words, $key) . '</p>'
        . '<p><a href="' . HOW_PATH . '">' . say($words, 'how_title') . '</a></p>'
        . '<p><a href="/">' . say($words, 'to_town') . '</a></p>';
    serve_door_page($words, $status, say($words, 'welcome_title'), $body, $headersOnly);
}

function serve_door_page(array $words, int $status, string $title, string $body, bool $headersOnly): void
{
    $page = strtr(DOOR_PAGE, ['{lang}' => $words['lang'], '{title}' => $title, '{body}' => $body]);
    respond($status, HTML, $page, ['Content-Security-Policy' => DOOR_PAGE_POLICY], $headersOnly);
}

/**
 * The front door's words in the visitor's language (see door_words), with the
 * language itself, and the devices a link may log in on.
 */
function visitor_words(array $config): array
{
    $language = request_language();
    return [
        ...door_words($config, $language),
        'lang' => $language,
        'friend_devices' => (string) FRIEND_DEVICES,
        'owner_devices' => (string) OWNER_DEVICES,
    ];
}

/**
 * The words at `$key`, each {place} in them filled from `$values` or else from the
 * words themselves (the owner's and the resident's names, the devices), escaped for
 * the page.
 */
function say(array $words, string $key, array $values = []): string
{
    $fill = [];
    foreach ([...$words, ...$values] as $name => $value) {
        if (is_string($value)) {
            $fill['{' . $name . '}'] = $value;
        }
    }
    return escaped(strtr($words[$key], $fill));
}

/**
 * `$text` escaped for the page, to go in an element or in an attribute's quotes.
 */
function escaped(string $text): string
{
    return htmlspecialchars($text, ENT_QUOTES | ENT_HTML5, 'UTF-8');
}

/**
 * The address of the page at `$path` for the link whose token is `$token` (see
 * serve_welcome), escaped for an attribute: whatever the token is, it stays in the
 * address's query and the attribute's quotes.
 */
function with_invite(string $path, string $token): string
{
    return escaped($path . '?invite=' . rawurlencode($token));
}
