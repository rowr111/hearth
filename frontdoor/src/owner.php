<?php

declare(strict_types=1);

/*
 * The owner at the front door: what their pages send and ask for that only hearth
 * can answer. Their forms (QUEUE_KINDS) are taken as forms are (see forms, where a
 * friend's note is taken too), and queued for hearth (see store); their pages' data
 * asked with a search or a question (READ_FIELDS) is queued too. Either is answered
 * at once with the item's id (202), and the app asks for hearth's answer at
 * ANSWER_PATH until it comes, given then as hearth's own page would have answered:
 * its status and body. A request is never held open for it: PHP's own server
 * answers one request at a time, so hearth's own turn would wait behind it, and a
 * web host's PHP has few to spare.
 *
 * Revoking a friend's invite stops their link, and every device it logged in, at
 * once, before hearth hears of it. An invite, or a new link for a friend, is kept by
 * hearth (it checks the username, and keeps the friend); its link is made here, as
 * only the front door checks links, when hearth's answer is first given to the page
 * that asked, and shown that once (see link_made).
 */

namespace FrontDoor;

// Where the app asks for hearth's answer to what it queued.
const ANSWER_PATH = '/api/answer';
// The searches and questions the owner's pages ask their data with, by path: a page
// asked with any of them is queued for hearth, which alone can make it.
const READ_FIELDS = ['/api/note' => ['hide'], '/api/friends' => ['q', 'revoke']];

/**
 * If the owner's page asked for `$path` with a search or a question (READ_FIELDS),
 * queue it for hearth (see enqueue_read), and answer at once with its id (or 429,
 * if this device has as much waiting as it may: see enqueue): whether it did. The owner is `$owner`, as logged in on this device (see visitor).
 */
function take_owners_read(array $config, string $path, string $language, array $owner, bool $headersOnly): bool
{
    $asked = [];
    foreach (READ_FIELDS[$path] ?? [] as $name) {
        $value = $_GET[$name] ?? '';
        if (is_string($value) && $value !== '') {
            $asked[$name] = $value;
        }
    }
    if ($asked === []) {
        return false;
    }
    try {
        $id = enqueue_read(open_store($config), $path, $language, $asked, $owner['device']);
    } catch (\InvalidArgumentException) {
        respond(400, JSON, '{}', [], $headersOnly);
        return true;
    } catch (\OverflowException) {
        respond(429, JSON, '{}', [], $headersOnly);
        return true;
    }
    respond(202, JSON, json_encode(['queued' => $id], JSON_THROW_ON_ERROR), [], $headersOnly);
    return true;
}

/**
 * Hearth's answer to what this device queued (?id=), as hearth's own page would have
 * answered (its status and body), with an invite's link the first time it is given;
 * 202 again while hearth has not answered; not found for anything this device did
 * not queue. `$visitor` is who is logged in on it.
 */
function serve_answer(array $config, ?array $visitor, bool $headersOnly): void
{
    $id = $_GET['id'] ?? '';
    $found = $visitor === null || !is_string($id) ? null : answer_for(open_store($config), $id, $visitor['device']);
    if ($found === null) {
        respond(404, JSON, '{}', [], $headersOnly);
        return;
    }
    $answer = $found['answer'];
    if ($answer === null) {
        respond(202, JSON, json_encode(['queued' => $id], JSON_THROW_ON_ERROR), [], $headersOnly);
        return;
    }
    // An invite, or a new link, hearth has kept: its link, made now, given once.
    $address = own_address();
    if ($answer->status === 200 && in_array($found['kind'], LINK_KINDS, true) && $address !== null) {
        $link = link_made(open_store($config), $id, $found['kind'], $answer, $address);
        if ($link !== null) {
            $answer->body->link = $link;
        }
    }
    respond((int) $answer->status, JSON, json_encode($answer->body, JSON_THROW_ON_ERROR), [], $headersOnly);
}
