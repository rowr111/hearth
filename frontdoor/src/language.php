<?php

declare(strict_types=1);

/*
 * The language a visitor is answered in, chosen as hearth chooses it (see hearth's
 * site/language.py): the picker's choice, kept in a cookie, wins. Without one, of
 * the two, the one the browser ranks higher in its Accept-Language header, in any
 * region of it, or English when it asks for neither. Choosing on the picker the
 * language the browser asks for anyway clears the cookie, so the pages follow the
 * browser again.
 */

namespace FrontDoor;

const ENGLISH = 'en';
const LANGUAGES = ['en', 'ja'];
// The cookie keeping the picker's choice, named as hearth names it, and how long a
// choice is kept, in seconds.
const LANGUAGE_COOKIE = 'hearth_language';
const LANGUAGE_KEPT_FOR = 365 * 24 * 60 * 60;

/**
 * The language to answer a request in: the picker's choice in its Cookie header,
 * if it names one of the two (in its cookie as named over HTTPS, if it came that
 * way, `$secure`: see language_cookie_name), or else the browser's (see
 * browser_language).
 */
function chosen_language(?string $cookieHeader, ?string $acceptLanguage, bool $secure = false): string
{
    $kept = kept_language($cookieHeader, $secure);
    return in_array($kept, LANGUAGES, true) ? $kept : browser_language($acceptLanguage);
}

/**
 * The language to answer the request being served in (see chosen_language): by its
 * Cookie and Accept-Language headers, and whether it came over HTTPS.
 */
function request_language(): string
{
    return chosen_language($_SERVER['HTTP_COOKIE'] ?? null, $_SERVER['HTTP_ACCEPT_LANGUAGE'] ?? null, over_https());
}

/**
 * Of the two, the language the browser ranks higher in its Accept-Language header
 * ("fr-FR, ja;q=0.9, en;q=0.8"), in any region of it, or English if it asks for
 * neither. One it marks q=0 it does not want, and a part that cannot be read is
 * left out; of two it ranks the same, the first it names.
 */
function browser_language(?string $acceptLanguage): string
{
    $best = null;
    foreach (explode(',', $acceptLanguage ?? '') as $part) {
        [$tag, $parameters] = array_pad(explode(';', $part, 2), 2, '');
        $code = explode('-', strtolower(trim($tag)), 2)[0];
        $weight = language_weight($parameters);
        if (!in_array($code, LANGUAGES, true) || $weight === null || $weight <= 0) {
            continue;
        }
        if ($best === null || $weight > $best[0]) {
            $best = [$weight, $code];
        }
    }
    return $best[1] ?? ENGLISH;
}

/**
 * A language's weight from its parameters ("q=0.8"): 1 if it has none, or null if
 * it cannot be read.
 */
function language_weight(string $parameters): ?float
{
    foreach (explode(';', $parameters) as $parameter) {
        [$name, $value] = array_pad(explode('=', trim($parameter), 2), 2, '');
        if (strtolower($name) === 'q') {
            $value = trim($value);
            if (!is_numeric($value)) {
                return null;
            }
            $weight = (float) $value;
            return $weight >= 0 && $weight <= 1 ? $weight : null;
        }
    }
    return 1.0;
}

/**
 * The picker's choice in a request's Cookie header, if there is one, in its cookie
 * as named for a request over HTTPS or not (`$secure`). Read by hand, as hearth reads
 * it, since other sites may set cookies of any shape at all.
 */
function kept_language(?string $cookieHeader, bool $secure = false): ?string
{
    foreach (explode(';', $cookieHeader ?? '') as $part) {
        [$name, $value] = array_pad(explode('=', trim($part), 2), 2, '');
        if ($name === language_cookie_name($secure)) {
            return trim(trim($value), '"');
        }
    }
    return null;
}

/**
 * The Set-Cookie header for choosing `$choice` (one of LANGUAGES) on the picker:
 * kept for a year, for every page, and out of scripts' reach, and only ever sent
 * back over HTTPS when it was set over HTTPS (`$secure`); or, when the browser asks
 * for that language anyway, clearing the cookie, so the pages follow the browser
 * again.
 */
function language_cookie(string $choice, ?string $acceptLanguage, bool $secure): string
{
    $keep = $choice !== browser_language($acceptLanguage);
    [$value, $age] = $keep ? [$choice, LANGUAGE_KEPT_FOR] : ['', 0];
    $cookie = language_cookie_name($secure) . "={$value}; Max-Age={$age}; Path=/; SameSite=Lax; HttpOnly";
    return $secure ? $cookie . '; Secure' : $cookie;
}

/**
 * What the picker's cookie is called: over HTTPS (`$secure`), with COOKIE_PREFIX,
 * so no other site under the same domain can set it; otherwise as hearth names it.
 */
function language_cookie_name(bool $secure): string
{
    return $secure ? COOKIE_PREFIX . LANGUAGE_COOKIE : LANGUAGE_COOKIE;
}
