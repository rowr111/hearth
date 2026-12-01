<?php

declare(strict_types=1);

/*
 * What hearth sent the front door to serve, kept in its data folder, out of the web
 * folder's reach: the public view's data in each language, and the shell (the
 * app's page and files, the stylesheet, and the town's art and map) with the
 * version they make. Nothing here takes a file name from what it is sent: data is
 * kept only for the paths in SENT_DATA, each in a file named there, and the app's
 * files are listed under names the front door gives them. Every file is written
 * whole, beside the one it replaces and renamed over it, so a visitor never reads
 * half of one; a new shell goes in a folder of its own, the one before it kept a
 * while for visitors still reading it.
 */

namespace FrontDoor;

// The public view's data hearth sends, by the path (and query) the app asks for it
// at, each with the name of the file it is kept in.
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
];

// The types of the app's files that are kept, by extension, as hearth serves them;
// what an app's file may be called (in its build's assets folder, of one of those
// types); and the most a shell may have.
const APP_TYPES = [
    'js' => 'text/javascript; charset=utf-8',
    'css' => 'text/css; charset=utf-8',
];
const APP_FILE = '~^/assets/[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.(js|css)$~';
const MOST_APP_FILES = 100;
// What a shell's version may look like (hearth's are twelve hex digits).
const SHELL_VERSION = '~^[A-Za-z0-9._-]{1,64}$~';

/**
 * Why data hearth sent (`$sent`, as {"data": {language: {path: JSON text}}}) cannot
 * be taken, or null if it can.
 */
function data_problem(array $sent): ?string
{
    $data = $sent['data'] ?? null;
    if (!is_array($data) || $data === []) {
        return 'no data';
    }
    foreach ($data as $language => $paths) {
        if (!in_array($language, LANGUAGES, true) || !is_array($paths)) {
            return 'not a language here';
        }
        foreach ($paths as $path => $text) {
            if (!array_key_exists($path, SENT_DATA)) {
                return 'not a path here';
            }
            if (!is_string($text) || !json_validate($text)) {
                return 'not JSON';
            }
        }
    }
    return null;
}

/**
 * Keep data hearth sent (see data_problem), each in its own file.
 */
function keep_data(array $config, array $sent): void
{
    foreach ($sent['data'] as $language => $paths) {
        foreach ($paths as $path => $text) {
            write_whole(data_file($config, $language, $path), $text);
        }
    }
}

/**
 * The data last sent for `$path` in `$language`, as JSON text, or null if none has
 * been.
 */
function sent_data(array $config, string $language, string $path): ?string
{
    if (!in_array($language, LANGUAGES, true) || !array_key_exists($path, SENT_DATA)) {
        return null;
    }
    $file = data_file($config, $language, $path);
    return is_file($file) ? (string) file_get_contents($file) : null;
}

function data_file(array $config, string $language, string $path): string
{
    return $config['data'] . '/sent/' . $language . '/' . SENT_DATA[$path] . '.json';
}

/**
 * Why a shell hearth sent cannot be taken, or null if it can: its version, the
 * app's page, its files by path, the stylesheet, and the town's art and map, all as
 * text, the art and map as JSON.
 */
function shell_problem(array $shell): ?string
{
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
 * Keep a shell hearth sent (see shell_problem) in a folder of its own, then make it
 * the one served, and let go of all but it and the one before.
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
    $listed = [];
    foreach (array_values(array_keys($shell['files'])) as $number => $path) {
        $extension = pathinfo($path, PATHINFO_EXTENSION);
        $file = $number . '.' . $extension;
        write_whole($folder . '/files/' . $file, $shell['files'][$path]);
        $listed[$path] = $file;
    }
    write_whole($folder . '/files.json', json_encode($listed, JSON_THROW_ON_ERROR));
    write_whole(
        shells_folder($config) . '/current.json',
        json_encode(['folder' => $name, 'version' => $shell['version']], JSON_THROW_ON_ERROR),
    );
    $keep = [$name, $before['folder'] ?? null];
    foreach (glob(shells_folder($config) . '/*', GLOB_ONLYDIR) ?: [] as $old) {
        $oldName = basename($old);
        if (!in_array($oldName, $keep, true) && preg_match('~^[0-9a-f]{16}$~', $oldName)) {
            remove_folder($old);
        }
    }
}

/**
 * The shell served now, as {"folder", "version"}, or null before hearth has sent
 * one.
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
 * A part of the shell served now (`$part`: 'page.html', 'style.css', 'art.json' or
 * 'map.json'), or null before hearth has sent one.
 */
function shell_part(array $config, string $part): ?string
{
    $current = current_shell($config);
    if ($current === null) {
        return null;
    }
    $file = shells_folder($config) . '/' . $current['folder'] . '/' . $part;
    return is_file($file) ? (string) file_get_contents($file) : null;
}

/**
 * One of the app's files in the shell served now, by the path it is served at, as
 * [its body, its type], or null if it has none by that path.
 */
function app_file(array $config, string $path): ?array
{
    $listed = shell_part($config, 'files.json');
    if ($listed === null || !preg_match(APP_FILE, $path, $match)) {
        return null;
    }
    $file = json_decode($listed, true)[$path] ?? null;
    $current = current_shell($config);
    if (!is_string($file) || $current === null) {
        return null;
    }
    $body = shells_folder($config) . '/' . $current['folder'] . '/files/' . $file;
    return is_file($body) ? [(string) file_get_contents($body), APP_TYPES[$match[1]]] : null;
}

function shells_folder(array $config): string
{
    return $config['data'] . '/shells';
}

/**
 * Write `$text` to `$file` whole: beside it first, then renamed over it, so no one
 * ever reads half of it. Its folder is made if need be, for the front door alone.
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
