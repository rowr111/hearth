<?php

declare(strict_types=1);

/*
 * The owner at the front door: what their pages send and ask for that only hearth
 * can answer. Their forms (QUEUE_KINDS, taken in forms) and their pages' data asked
 * with a search or a question (READ_FIELDS) are queued for hearth (see store) and
 * answered at once with the item's id (202); the app asks for hearth's answer at
 * ANSWER_PATH until it comes. A request is never held open for it: PHP's own server
 * answers one at a time, so hearth's turn would wait behind it.
 *
 * Revoking a friend's invite stops their link, and every device it logged in, at
 * once. An invite or a new link is kept by hearth; its link is made here, as only
 * the front door checks links, and shown once to the page that asked (see
 * link_made).
 */

namespace FrontDoor;

// Where the app asks for hearth's answer to what it queued.
const ANSWER_PATH = '/api/answer';
// The searches and questions the owner's pages ask their data with, by path: a page
// asked with any of them is queued for hearth, which alone can make it.
const READ_FIELDS = ['/api/note' => ['hide'], '/api/friends' => ['q', 'revoke']];
// What else of such a page's address goes along once it is queued, by path: the
// note page's open month, kept open while its question is asked.
const READ_ALONG = ['/api/note' => ['month']];

/**
 * If the owner's page asked for `$path` with a search or a question (READ_FIELDS),
 * queue it for hearth (see enqueue_read), and answer at once with its id (or 429,
 * if this device has as much waiting as it may: see enqueue): whether it did. The
 * owner is `$owner`, as logged in on this device (see visitor).
 */
function take_owners_read(array $config, string $path, string $language, array $owner, bool $headersOnly): bool
{
    $asked = asked_fields(READ_FIELDS[$path] ?? []);
    if ($asked === []) {
        return false;
    }
    $asked += asked_fields(READ_ALONG[$path] ?? []);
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
 * The fields named `$names` this request was asked with, each a text not empty.
 *
 * @return array<string, string>
 */
function asked_fields(array $names): array
{
    $asked = [];
    foreach ($names as $name) {
        $value = $_GET[$name] ?? '';
        if (is_string($value) && $value !== '') {
            $asked[$name] = $value;
        }
    }
    return $asked;
}

/**
 * Hearth's answer to what this device queued (?id=), as hearth's own page would have
 * answered (its status and body), with an invite's link the first time it is given;
 * 202 again, with what to say while it waits, while hearth has not answered; not
 * found for anything this device did not queue. `$visitor` is who is logged in.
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
        $waiting = door_words($config, request_language())['waiting'];
        $still = ['queued' => $id, 'waiting' => $waiting];
        respond(202, JSON, json_encode($still, JSON_THROW_ON_ERROR), [], $headersOnly);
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
