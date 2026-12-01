<?php

declare(strict_types=1);

/*
 * The forms the front door takes, for hearth to do: the owner's (QUEUE_KINDS), and a
 * friend's, who may only leave a note (FRIEND_KINDS), which hearth leaves as theirs
 * whatever it says it is from. A form is taken only from a device someone is logged
 * in on, from the front door's own page, as JSON, and queued for hearth (see store),
 * answered at once with the item's id (202); the app asks for hearth's answer at
 * ANSWER_PATH until it comes (see owner).
 *
 * A friend's note is counted first, as hearth counts them: once they have left as
 * many in a day as hearth says a friend may (see notes_a_day), another is refused
 * here (429), before anything reaches hearth or costs anything. Until hearth has said
 * how many, none is taken. And a friend's forms, as logging in is, are limited
 * to so many tries from one network address in a few minutes (see may_try); the
 * owner's are not.
 *
 * The owner's forms are signed on their own devices, as only hearth can check (see
 * hearth's frontdoor/devices.py), so the front door does none of what they ask
 * itself: a friend whose invite the owner revokes here is cut off once hearth has
 * revoked it, and names them so at its next turn at the queue (see exchange).
 */

namespace FrontDoor;

// What a friend may send, by the path the app sends it to: a note.
const FRIEND_KINDS = ['/api/note'];

/**
 * Take a form the owner's page, or a friend's, sent to `$path` (one of QUEUE_KINDS):
 * queued for hearth, and answered at once with its id; or refused, with nothing
 * said, so the app says it could not be sent, or, for a friend who has left the
 * day's notes, saying so. Its fields are as hearth takes the app's forms (a JSON
 * object of text, MOST_FIELDS at most), the token hearth's own page sends them with
 * left out.
 */
function take_form(array $config, string $path): void
{
    $visitor = visitor($config);
    $friend = $visitor !== null && !$visitor['owner'];
    if ($visitor === null || ($friend && !in_array($path, FRIEND_KINDS, true))) {
        respond(404, JSON, '{}');
        return;
    }
    if (!from_here()) {
        respond(403, JSON, '{}');
        return;
    }
    $language = request_language();
    if ($friend && !may_try($config)) {
        refuse_form($config, $language, 'too_often');
        return;
    }
    if (!str_starts_with((string) ($_SERVER['CONTENT_TYPE'] ?? ''), 'application/json')) {
        respond(415, JSON, '{}');
        return;
    }
    $body = (string) file_get_contents('php://input', false, null, 0, MOST_FIELD_BYTES + 1);
    $fields = json_decode($body, true);
    if (strlen($body) > MOST_FIELD_BYTES || !is_array($fields) || (array_is_list($fields) && $fields !== [])) {
        respond(400, JSON, '{}');
        return;
    }
    unset($fields['token']);
    $most = notes_a_day($config);
    if ($friend && $most === null) {
        respond(503, JSON, '{}');
        return;
    }
    $store = open_store($config);
    try {
        $id = whole($store, function () use ($store, $path, $language, $fields, $visitor, $friend, $most): ?string {
            if ($friend && notes_left($store, $visitor['person']) >= $most) {
                return null;
            }
            return enqueue($store, $path, $visitor['person'], $language, $fields, 'POST', $visitor['device']);
        });
    } catch (\InvalidArgumentException) {
        respond(400, JSON, '{}');
        return;
    }
    if ($id === null) {
        refuse_form($config, $language, 'written_out');
        return;
    }
    respond(202, JSON, json_encode(['queued' => $id], JSON_THROW_ON_ERROR));
}

/**
 * Refuse a form for having asked too often (429), saying why in the front door's
 * words at `$key`, in `$language`.
 */
function refuse_form(array $config, string $language, string $key): void
{
    // Plain text, as hearth's own answers are: the app escapes what it shows.
    $refused = ['refused' => [door_words($config, $language)[$key]]];
    respond(429, JSON, json_encode($refused, JSON_THROW_ON_ERROR));
}
