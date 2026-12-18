<?php

declare(strict_types=1);

/*
 * What hearth pushes to the front door (PUSH_PATHS). The shell's answer names the
 * paintings and tunes kept, so hearth sends only the rest; hearth's turn at the
 * queue is answered with what is waiting, who is watching and what is wanted.
 *
 * A push is taken only if small enough, signed with the shared secret, within
 * PUSH_WINDOW_MS and later than the last; one at a time. It comes packed in letters
 * and digits, unpacked only once its signature is checked.
 */

namespace FrontDoor;

const MAX_PUSH_BYTES = 4 * 1024 * 1024;
const PUSH_WINDOW_MS = 5 * 60 * 1000;
const PUSH_PATHS = [
    '/from-hearth/shell',
    '/from-hearth/data',
    '/from-hearth/queue',
    '/from-hearth/painting',
    '/from-hearth/tunes',
];
// What a packed push is written in: base64url's letters, without its "=".
const PACKED_LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';
// hearth pushes every second while it runs, so a longer gap than this, in seconds,
// means it is away.
const AWAY_AFTER_SECONDS = 15;

/**
 * Where the time of hearth's last push taken is kept, by hearth's clock; the file
 * is written again at each push.
 */
function last_push_file(array $config): string
{
    return $config['data'] . '/last-push.txt';
}

/**
 * Whether hearth has not pushed for AWAY_AFTER_SECONDS, by the last push file's
 * modification time, so only the front door's clock counts.
 */
function hearth_away(array $config): bool
{
    $last = last_push_file($config);
    clearstatcache(true, $last);
    $at = is_file($last) ? filemtime($last) : false;
    return $at === false || time() - $at > AWAY_AFTER_SECONDS;
}

/**
 * Take a push to `$path`: its status, and what to answer.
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
        '/from-hearth/tunes' => tunes_problem($sent),
    };
    if ($problem !== null) {
        return [400, ['refused' => $problem]];
    }
    return one_at_a_time($config, function () use ($config, $path, $sent, $sentAt, $json): array {
        $last = last_push_file($config);
        if (is_file($last) && $sentAt <= (int) file_get_contents($last)) {
            return [409, ['refused' => 'sent before']];
        }
        // A PDOException, from the queue's database, is a RuntimeException too.
        try {
            if ($path === '/from-hearth/queue') {
                // Its answers as sent, so an empty object stays one.
                $answers = json_decode($json)->answers;
                $answer = exchange($config, [...$sent, 'answers' => $answers]);
            } else {
                match ($path) {
                    '/from-hearth/shell' => keep_shell($config, $sent),
                    '/from-hearth/painting' => keep_painting($config, $sent),
                    '/from-hearth/tunes' => keep_tunes($config, $sent),
                    default => keep_data($config, $sent),
                };
                $answer = ['shell' => current_shell($config)['version'] ?? null];
                if ($path === '/from-hearth/shell') {
                    $answer['paintings'] = works_held($config, PAINTINGS);
                    $answer['tunes'] = works_held($config, TUNES);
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
 * What hearth packed into `$body` (base64url, then gzip), or null.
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
 * Do `$work` holding the push lock, so two pushes never interleave.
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
 * The time in milliseconds, as hearth's pushes are timed.
 */
function now_ms(): int
{
    return (int) floor(microtime(true) * 1000);
}
