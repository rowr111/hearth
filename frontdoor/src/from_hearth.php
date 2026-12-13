<?php

declare(strict_types=1);

/*
 * What hearth sends the front door (see sent): the shell, to /from-hearth/shell,
 * answered with the numbers of the paintings kept here, so hearth sends only those
 * it does not have; the public view's data, to /from-hearth/data; each painting's
 * picture, once, to /from-hearth/painting; and hearth's turn at the queue
 * (see store), at /from-hearth/queue, which brings the answers to what it did and
 * the friends it has revoked, and is answered with what is waiting for it, who is
 * watching, the owner or friends, and which months of earlier letters are wanted,
 * and in whose view. Each push is checked before
 * anything is taken from it: no bigger than MAX_PUSH_BYTES; signed with the secret
 * only hearth and the front door share (HMAC-SHA256 over its time, its path and its
 * body, compared in constant time), so no one else can send one; within
 * PUSH_WINDOW_MS of the front door's clock, and later than the last push taken, so
 * none can be sent again. Until the front door has a secret, it takes nothing.
 * Pushes are taken one at a time. A push comes packed, as letters, digits, "-" and
 * "_" alone, so a host's web firewall finds nothing in it to turn away, and is
 * unpacked only once its signature shows it is hearth's (see unpacked).
 */

namespace FrontDoor;

const MAX_PUSH_BYTES = 4 * 1024 * 1024;
const PUSH_WINDOW_MS = 5 * 60 * 1000;
const PUSH_PATHS = ['/from-hearth/shell', '/from-hearth/data', '/from-hearth/queue', '/from-hearth/painting'];
// What a packed push is written in: base64url's letters, without its "=" (see
// unpacked).
const PACKED_LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';

/**
 * Take a push to `$path` (one of PUSH_PATHS): its status, and what to answer, which
 * on success is the version of the shell the front door now serves, or, for hearth's
 * turn at the queue, what is waiting for it there, who is watching, and which months
 * are wanted.
 */
function take_push(array $config, string $path): array
{
    $secret = $config['secret'] ?? '';
    if (!is_string($secret) || $secret === '') {
        return [403, ['refused' => 'no secret here yet']];
    }
    if ((int) ($_SERVER['CONTENT_LENGTH'] ?? 0) > MAX_PUSH_BYTES) {
        return [413, ['refused' => 'too big']];
    }
    $body = (string) file_get_contents('php://input', false, null, 0, MAX_PUSH_BYTES + 1);
    if (strlen($body) > MAX_PUSH_BYTES) {
        return [413, ['refused' => 'too big']];
    }
    $time = $_SERVER['HTTP_X_HEARTH_TIME'] ?? '';
    $signature = $_SERVER['HTTP_X_HEARTH_SIGNATURE'] ?? '';
    if (!is_string($time) || !preg_match('~^[0-9]{1,16}$~', $time) || !is_string($signature)) {
        return [403, ['refused' => 'not signed']];
    }
    $expected = hash_hmac('sha256', $time . "\n" . $path . "\n" . $body, $secret);
    if (!hash_equals($expected, $signature)) {
        return [403, ['refused' => 'not signed']];
    }
    $sentAt = (int) $time;
    if (abs(now_ms() - $sentAt) > PUSH_WINDOW_MS) {
        return [403, ['refused' => 'not now']];
    }
    $json = unpacked($body);
    if ($json === null) {
        return [400, ['refused' => 'not packed']];
    }
    $sent = json_decode($json, true);
    if (!is_array($sent)) {
        return [400, ['refused' => 'not JSON']];
    }
    $problem = match ($path) {
        '/from-hearth/shell' => shell_problem($sent),
        '/from-hearth/data' => data_problem($sent),
        '/from-hearth/queue' => turn_problem($sent),
        '/from-hearth/painting' => painting_problem($sent),
    };
    if ($problem !== null) {
        return [400, ['refused' => $problem]];
    }
    return one_at_a_time($config, function () use ($config, $path, $sent, $sentAt, $json): array {
        $last = $config['data'] . '/last-push.txt';
        if (is_file($last) && $sentAt <= (int) file_get_contents($last)) {
            return [409, ['refused' => 'sent before']];
        }
        // A PDOException, from the queue's database, is a RuntimeException too.
        try {
            if ($path === '/from-hearth/queue') {
                // Its answers kept as hearth sent them, so an empty object in one
                // stays one.
                $answers = json_decode($json)->answers;
                $answer = exchange($config, [...$sent, 'answers' => $answers]);
            } else {
                match ($path) {
                    '/from-hearth/shell' => keep_shell($config, $sent),
                    '/from-hearth/painting' => keep_painting($config, $sent),
                    default => keep_data($config, $sent),
                };
                $answer = ['shell' => current_shell($config)['version'] ?? null];
                if ($path === '/from-hearth/shell') {
                    $answer['paintings'] = paintings_held($config);
                }
            }
            write_whole($last, (string) $sentAt);
        } catch (\RuntimeException) {
            return [503, ['refused' => 'cannot keep it just now']];
        }
        return [200, $answer];
    });
}

/**
 * What hearth packed into a push's `$body` (see hearth's sending.packed): its
 * letters, digits, "-" and "_" read as base64url, then decompressed with gzip, to
 * no more than MAX_PUSH_BYTES; or null if it is not that.
 */
function unpacked(string $body): ?string
{
    if (strspn($body, PACKED_LETTERS) !== strlen($body)) {
        return null;
    }
    $compressed = base64_decode(strtr($body, '-_', '+/'), true);
    if ($compressed === false) {
        return null;
    }
    $json = @gzdecode($compressed, MAX_PUSH_BYTES);
    return is_string($json) ? $json : null;
}

/**
 * Do `$work` while holding the front door's lock on what it is sent, so two pushes
 * never interleave; its answer.
 */
function one_at_a_time(array $config, callable $work): array
{
    if (!is_dir($config['data']) && !mkdir($config['data'], 0700, true) && !is_dir($config['data'])) {
        return [503, ['refused' => 'cannot keep it just now']];
    }
    $lock = fopen($config['data'] . '/push.lock', 'c');
    if ($lock === false || !flock($lock, LOCK_EX)) {
        return [503, ['refused' => 'cannot keep it just now']];
    }
    try {
        return $work();
    } finally {
        flock($lock, LOCK_UN);
        fclose($lock);
    }
}

/**
 * The front door's clock, in milliseconds since 1970, as hearth's pushes are timed.
 */
function now_ms(): int
{
    return (int) floor(microtime(true) * 1000);
}
