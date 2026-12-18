<?php

declare(strict_types=1);

/*
 * The forms the front door takes, for hearth to do: the owner's (QUEUE_KINDS), and a
 * friend's note or gift (FRIEND_KINDS), left as theirs whatever it says it is from.
 * A form is taken only from a device someone is logged in on, from the front door's
 * own page, as JSON, and only while hearth is in touch (see hearth_away), so none
 * waits in the queue for a hearth that is not there; it is queued (see store) and
 * answered at once with the item's id (202), and the app asks for hearth's answer
 * at ANSWER_PATH (see owner).
 *
 * A friend's note or gift is counted first: past as many of that kind in a day as
 * hearth says a friend may (see a_day), another is refused here (429), and so is
 * one of the day's gifts they left already (409); until hearth has said how many,
 * none is taken. Their own gift form is marked so (see their_gift_form), as hearth
 * never learns who left a gift anonymously. A friend's forms are also limited to so
 * many tries from one network address (see may_try).
 *
 * The owner's forms are signed on their own devices, as only hearth can check (see
 * hearth's frontdoor/devices.py), so the front door does none of what they ask
 * itself.
 */

namespace FrontDoor;

/**
 * Take a form sent to `$path` (one of QUEUE_KINDS): queued for hearth, and answered
 * at once with its id and what to say while it waits (202); or refused, with
 * nothing said (the app says it could not be sent), or saying why: for a friend
 * who may not leave it now (see friend_refusal), a device with as much waiting as
 * it may have (see enqueue), or while hearth is away (503). Its fields are as
 * hearth takes the app's forms, the token hearth's own page sends them with left
 * out.
 */
function take_form(array $config, string $path): void
{
    $visitor = visitor($config);
    $friend = $visitor !== null && !$visitor['owner'];
    if ($visitor === null || ($friend && !array_key_exists($path, FRIEND_KINDS))) {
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
    $offering = $fields['offering'] ?? null;
    if ($path === GIFT && !(is_string($offering) && preg_match(OFFERING_ID, $offering))) {
        respond(400, JSON, '{}');
        return;
    }
    $most = $friend ? a_day($config, FRIEND_KINDS[$path]['a_day']) : null;
    if ($friend && $most === null) {
        respond(503, JSON, '{}');
        return;
    }
    if (hearth_away($config)) {
        refuse_form($config, $language, 'away', 503);
        return;
    }
    $store = open_store($config);
    try {
        $taken = whole($store, function () use ($store, $path, $language, $fields, $visitor, $friend, $most): array {
            $refused = $friend ? friend_refusal($store, $visitor['person'], $path, $fields, $most) : null;
            if ($refused !== null) {
                return ['refused' => $refused];
            }
            return ['queued' => enqueue($store, $path, $visitor['person'], $language, $fields, 'POST', $visitor['device'])];
        });
    } catch (\InvalidArgumentException) {
        respond(400, JSON, '{}');
        return;
    } catch (\OverflowException) {
        refuse_form($config, $language, 'too_often');
        return;
    }
    if (isset($taken['refused'])) {
        refuse_form($config, $language, $taken['refused']['key'], $taken['refused']['status']);
        return;
    }
    $waiting = door_words($config, $language)['waiting'];
    respond(202, JSON, json_encode([...$taken, 'waiting' => $waiting], JSON_THROW_ON_ERROR));
}

/**
 * Why the friend `$person` may not leave a form of `$kind` (one of FRIEND_KINDS)
 * with `$fields` now, as its status and the key of the front door's words saying
 * so, or null if they may: they have left `$most` of that kind lately (see
 * left_lately), 429; or, for a gift, they left that one of the day's already (see
 * gifts_left_lately), 409.
 *
 * @return array{status: int, key: string}|null
 */
function friend_refusal(\PDO $store, string $person, string $kind, array $fields, int $most): ?array
{
    if (left_lately($store, $person, $kind) >= $most) {
        return ['status' => 429, 'key' => FRIEND_KINDS[$kind]['used_up']];
    }
    if ($kind === GIFT && in_array($fields['offering'] ?? null, gifts_left_lately($store, $person), true)) {
        return ['status' => 409, 'key' => 'gift_left'];
    }
    return null;
}

/**
 * Refuse a form (429, for having asked too often, unless `$status` says otherwise),
 * saying why in the front door's words at `$key`, in `$language`.
 */
function refuse_form(array $config, string $language, string $key, int $status = 429): void
{
    // Plain text, as hearth's own answers are: the app escapes what it shows.
    $refused = ['refused' => [door_words($config, $language)[$key]]];
    respond($status, JSON, json_encode($refused, JSON_THROW_ON_ERROR));
}

/**
 * The friend `$person`'s own Town page panels (`$panels`, the JSON hearth sent), with
 * their gift form marked as only the front door can, since hearth never learns who
 * left a gift anonymously: each of the day's gifts they left lately (see
 * gifts_left_lately) as left, and, once they have left as many as a friend may in a
 * day, what the front door says of it, in `$language` (`spent`), which the app shows
 * in place of the form. As they were if they carry no form, or hearth has not said
 * how many a friend may leave.
 */
function their_gift_form(array $config, string $person, string $language, string $panels): string
{
    $data = json_decode($panels, false);
    // The form is the right panel's, as hearth's panels carry it.
    $form = $data->right->gift ?? null;
    $most = a_day($config, FRIEND_KINDS[GIFT]['a_day']);
    if (!is_object($form) || !is_array($form->kinds ?? null) || $most === null) {
        return $panels;
    }
    $store = open_store($config);
    $left = gifts_left_lately($store, $person);
    foreach ($form->kinds as $kind) {
        foreach (is_object($kind) && is_array($kind->gifts ?? null) ? $kind->gifts : [] as $gift) {
            if (is_object($gift) && in_array((string) ($gift->id ?? ''), $left, true)) {
                $gift->left = true;
            }
        }
    }
    if (left_lately($store, $person, GIFT) >= $most) {
        $form->spent = door_words($config, $language)[FRIEND_KINDS[GIFT]['used_up']];
    }
    return json_encode($data, JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
}
