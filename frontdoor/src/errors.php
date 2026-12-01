<?php

declare(strict_types=1);

/*
 * What goes wrong at the front door: never shown to whoever asked (see index.php),
 * but kept in a log in its data folder, for the owner to read over SSH. The log stays
 * small whatever goes wrong, and whatever a request sent:
 *
 * - each entry is one line of plain text (see log_line), saying what went wrong and
 *   where, at most MOST_ENTRY_BYTES, with nothing the code was given: no stack
 *   trace, whose values could be what a request sent;
 * - a request logs MOST_ENTRIES at most, and then that there was more;
 * - once the log is past MOST_LOG_BYTES, it is moved aside, over the one moved aside
 *   before, and a new one begun, so the two never take much more than twice that.
 *
 * Only what PHP cannot hand over (running out of memory or time) is logged by PHP
 * itself, in its own short words, to the same log.
 */

namespace FrontDoor;

const ERRORS_LOG = 'errors.log';
const ERRORS_LOG_BEFORE = 'errors.old.log';
const MOST_LOG_BYTES = 1024 * 1024;
const MOST_ENTRY_BYTES = 2048;
const MOST_ENTRIES = 20;
// What ends an entry cut short.
const CUT = ' (cut)';

/**
 * Keep what goes wrong in this request in the log in `$folder` (see the top of this
 * file), moving the log aside first if it has grown too big.
 */
function keep_errors(string $folder): void
{
    $log = $folder . '/' . ERRORS_LOG;
    if (is_file($log) && filesize($log) > MOST_LOG_BYTES) {
        // Another request may have moved it aside just now.
        @rename($log, $folder . '/' . ERRORS_LOG_BEFORE);
    }
    ini_set('error_log', $log);
    $logged = 0;
    $log_one = function (string $entry) use (&$logged): void {
        $logged += 1;
        if ($logged <= MOST_ENTRIES) {
            error_log(log_line($entry));
        } elseif ($logged === MOST_ENTRIES + 1) {
            error_log('More went wrong in this request, not logged.');
        }
    };
    set_error_handler(function (int $level, string $message, string $file, int $line) use ($log_one): bool {
        // Silenced where it happened (@), as where a file may be gone already.
        if ((error_reporting() & $level) !== 0) {
            $log_one(error_name($level) . ': ' . $message . ' in ' . $file . ':' . $line);
        }
        return true;
    });
    set_exception_handler(function (\Throwable $error) use ($log_one): void {
        $log_one(
            'Uncaught ' . $error::class . ': ' . $error->getMessage()
            . ' in ' . $error->getFile() . ':' . $error->getLine()
        );
        if (!headers_sent()) {
            http_response_code(500);
        }
    });
}

/**
 * An entry for the log, as one line of plain text: every byte that is not printable
 * ASCII (a line break, a control character, a byte of UTF-8) written as \xNN, so
 * no entry can pass for another, or break the log's text; and cut, if it is longer
 * than MOST_ENTRY_BYTES, to that, ending with CUT.
 */
function log_line(string $entry): string
{
    $long = strlen($entry) > MOST_ENTRY_BYTES;
    // Cut first, so a huge one is not all gone through; written out, it only grows.
    $line = (string) preg_replace_callback(
        '~[^\x20-\x7E]~',
        fn (array $byte): string => sprintf('\x%02X', ord($byte[0])),
        substr($entry, 0, MOST_ENTRY_BYTES),
    );
    if (!$long && strlen($line) <= MOST_ENTRY_BYTES) {
        return $line;
    }
    return substr($line, 0, MOST_ENTRY_BYTES - strlen(CUT)) . CUT;
}

/**
 * What an error of `$level` is called in the log.
 */
function error_name(int $level): string
{
    return match ($level) {
        E_WARNING, E_USER_WARNING => 'Warning',
        E_NOTICE, E_USER_NOTICE => 'Notice',
        E_DEPRECATED, E_USER_DEPRECATED => 'Deprecated',
        default => 'Error',
    };
}
