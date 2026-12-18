<?php

declare(strict_types=1);

/*
 * The front door's own database (SQLite), in its data folder, out of the web
 * folder's reach: invites and logged-in devices, the queue for hearth with its
 * answers, a day of friends' notes and gifts to count them, tries at what is
 * limited, and what is wanted while looked at.
 *
 * It keeps SQLite's own journal, not a write-ahead log, which needs every reader
 * on one machine; a web host's storage may be shared between machines.
 */

namespace FrontDoor;

const STORE_FILE = 'store.sqlite3';
// Seconds a request waits for another's write.
const STORE_TIMEOUT = 5;
// What may be queued (POST), pairing a device among it, as hearth alone checks the
// owner's devices; and what the owner's pages ask with a search or a question
// (GET), which only hearth can answer. Fields are limited as hearth limits forms.
const QUEUE_KINDS = [
    '/api/note', '/api/craft', '/api/hide', '/api/revoke', '/api/gift',
    '/api/invite', '/api/link', '/api/pair',
];
const READ_KINDS = ['/api/note', '/api/friends'];
// What a friend may send (hearth's FRIEND_ACTIONS), each with its daily rule in
// hearth's shell and the words for when they have used it up.
const FRIEND_KINDS = [
    '/api/note' => ['a_day' => 'notes_a_day', 'used_up' => 'written_out'],
    '/api/gift' => ['a_day' => 'gifts_a_day', 'used_up' => 'gifted_out'],
];
// An anonymous gift reaches hearth as from SOMEONE, so hearth never learns who left
// it (ANONYMOUSLY and SOMEONE as hearth's api/hollow.py and mail/people.py).
const GIFT = '/api/gift';
const ANONYMOUSLY = '1';
const SOMEONE = 'someone';
// A gift's id, written the one way hearth takes it (its FORM_ID), so each of the
// day's gifts is counted once.
const OFFERING_ID = '~^[1-9][0-9]{0,17}$~';
// The owner's forms whose answer gets a link made here: an invite, a new link.
const LINK_KINDS = ['/api/invite', '/api/link'];
const OWNER = 'keeper';
const FRIEND_ID = '~^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$~';
const MOST_FIELDS = 5;
const MOST_FIELD_BYTES = 16 * 1024;
// An item's id is random, so one made after the database is remade is never taken
// for an older one.
const QUEUE_ID = '~^[0-9a-f]{32}$~';
const MOST_WAITING = 20;
const MOST_ANSWER_BYTES = 512 * 1024;
const ANSWERS_KEPT_FOR_MS = 60 * 60 * 1000;
// Items one device may have waiting: far more than anyone sends by hand, so
// whoever has its login cannot pile up the queue.
const MOST_UNANSWERED = 50;
// A search or question asked again this soon gets the same asking, as the page
// asks every two seconds.
const READ_AGAIN_FOR_MS = 10 * 1000;
const MOST_REVOKED = 10000;
// An unanswered search or question is let go after this: the page gives up in 15 s
// and asks again, so none pile up while hearth is away.
const READS_WAIT_FOR_MS = 30 * 1000;
// A friend's note or gift is kept a day, as hearth counts notes, to count toward
// their day's; one hearth refused was never left.
const FRIEND_FORMS_COUNTED_FOR_MS = 24 * 60 * 60 * 1000;
const LEFT_LATELY = "method = 'POST' AND person = ? AND asked_at > ? "
    . "AND (answer IS NULL OR json_extract(answer, '$.status') = 200)";
// Tries one address may make at what is limited (logging in with a link, or a
// friend's form) in TRIES_COUNTED_FOR_MS.
const MOST_TRIES = 10;
const TRIES_COUNTED_FOR_MS = 10 * 60 * 1000;
// Data wanted while looked at: ANYONE for the public view (as hearth's sending.py
// has it), kept while a device counts as watching, and MOST_WANTED to a view (as
// hearth's), so no one can have hearth make more than a few.
const ANYONE = '';
const WANTED_FOR_MS = 90 * 1000;
const MOST_WANTED = 6;

const STORE_SCHEMA = <<<'SQL'
    CREATE TABLE IF NOT EXISTS queue (
        seq INTEGER PRIMARY KEY,
        id TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL,
        method TEXT NOT NULL DEFAULT 'POST',
        device TEXT,
        person TEXT NOT NULL,
        language TEXT NOT NULL,
        fields TEXT NOT NULL,
        asked_at INTEGER NOT NULL,
        answer TEXT,
        answered_at INTEGER,
        linked INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS invites (
        id INTEGER PRIMARY KEY,
        person TEXT NOT NULL,
        name TEXT,
        token_hash TEXT NOT NULL UNIQUE,
        devices INTEGER NOT NULL,
        made_at INTEGER NOT NULL,
        replaced_at INTEGER,
        revoked_at INTEGER
    );
    CREATE INDEX IF NOT EXISTS invites_by_person ON invites (person);
    CREATE TABLE IF NOT EXISTS sessions (
        id INTEGER PRIMARY KEY,
        token_hash TEXT NOT NULL UNIQUE,
        invite INTEGER NOT NULL REFERENCES invites (id),
        made_at INTEGER NOT NULL,
        seen_at INTEGER NOT NULL,
        ended_at INTEGER
    );
    CREATE INDEX IF NOT EXISTS sessions_by_invite ON sessions (invite);
    CREATE TABLE IF NOT EXISTS tries (
        who TEXT NOT NULL,
        at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS tries_by_who ON tries (who, at);
    CREATE TABLE IF NOT EXISTS wanted (
        person TEXT NOT NULL,
        path TEXT NOT NULL,
        asked_at INTEGER NOT NULL,
        PRIMARY KEY (person, path)
    );
    SQL;

/**
 * The front door's database, made first if need be; PDOException if it cannot be.
 */
function open_store(array $config): \PDO
{
    if (!is_dir($config['data']) && !mkdir($config['data'], 0700, true) && !is_dir($config['data'])) {
        throw new \RuntimeException('no data folder');
    }
    $store = new \PDO('sqlite:' . $config['data'] . '/' . STORE_FILE, null, null, [
        \PDO::ATTR_ERRMODE => \PDO::ERRMODE_EXCEPTION,
        \PDO::ATTR_DEFAULT_FETCH_MODE => \PDO::FETCH_ASSOC,
        \PDO::ATTR_TIMEOUT => STORE_TIMEOUT,
    ]);
    // What is let go is written over, not left where it was in the file (a note's
    // words, an address scrambled), for anyone who could read the file later.
    $store->exec('PRAGMA secure_delete = ON');
    $store->exec(STORE_SCHEMA);
    return $store;
}

/**
 * Queue what `$person` asked for, from `$device` (a token's hash), which alone is
 * told the answer: its id. InvalidArgumentException for an item hearth could not be
 * given; OverflowException past MOST_UNANSWERED waiting.
 */
function enqueue(
    \PDO $store,
    string $kind,
    string $person,
    string $language,
    array $fields,
    string $method = 'POST',
    ?string $device = null,
): string {
    $reads = $method === 'GET';
    if ($method !== 'POST' && !$reads) {
        throw new \InvalidArgumentException('not a way to ask here');
    }
    if (!in_array($kind, $reads ? READ_KINDS : QUEUE_KINDS, true)) {
        throw new \InvalidArgumentException('not a kind of item here');
    }
    if ($reads && $person !== OWNER) {
        throw new \InvalidArgumentException('the owner reads alone');
    }
    if ($person !== OWNER && !preg_match(FRIEND_ID, $person)) {
        throw new \InvalidArgumentException('no one here');
    }
    if (!in_array($language, LANGUAGES, true)) {
        throw new \InvalidArgumentException('not a language here');
    }
    if (count($fields) > MOST_FIELDS) {
        throw new \InvalidArgumentException('too many fields');
    }
    foreach ($fields as $name => $value) {
        if (!is_string($name) || !is_string($value)) {
            throw new \InvalidArgumentException('fields are text');
        }
    }
    // An object, even with no fields, as hearth reads them.
    $json = json_encode((object) $fields, JSON_THROW_ON_ERROR);
    if (strlen($json) > MOST_FIELD_BYTES) {
        throw new \InvalidArgumentException('too long');
    }
    if ($device !== null) {
        $waiting = $store->prepare('SELECT COUNT(*) FROM queue WHERE device = ? AND answer IS NULL');
        $waiting->execute([$device]);
        if ((int) $waiting->fetchColumn() >= MOST_UNANSWERED) {
            throw new \OverflowException('too many waiting');
        }
    }
    $id = bin2hex(random_bytes(16));
    $added = $store->prepare(
        'INSERT INTO queue (id, kind, method, device, person, language, fields, asked_at) '
        . 'VALUES (?, ?, ?, ?, ?, ?, ?, ?)'
    );
    $added->execute([$id, $kind, $method, $device, $person, $language, $json, now_ms()]);
    return $id;
}

/**
 * Queue the owner's search or question: its id, or the same asking's from the last
 * READ_AGAIN_FOR_MS, if asked after the device's last form was answered.
 */
function enqueue_read(\PDO $store, string $kind, string $language, array $fields, string $device): string
{
    return whole($store, function () use ($store, $kind, $language, $fields, $device): string {
        $asked = $store->prepare(
            "SELECT id FROM queue WHERE method = 'GET' AND kind = ? AND device = ? "
            . 'AND language = ? AND fields = ? AND asked_at >= ? AND asked_at > COALESCE(('
            . "SELECT MAX(answered_at) FROM queue WHERE device = ? AND method = 'POST'), 0) "
            . 'ORDER BY asked_at DESC LIMIT 1'
        );
        $json = json_encode((object) $fields, JSON_THROW_ON_ERROR);
        $asked->execute([$kind, $device, $language, $json, now_ms() - READ_AGAIN_FOR_MS, $device]);
        $id = $asked->fetchColumn();
        return is_string($id) ? $id : enqueue($store, $kind, OWNER, $language, $fields, 'GET', $device);
    });
}

/**
 * Hearth's answer to item `$id`, if `$device` asked it: ['answer' => null] until
 * there is one, kept as an object so an empty one stays one; with the item's kind.
 */
function answer_for(\PDO $store, string $id, string $device): ?array
{
    if (!preg_match(QUEUE_ID, $id)) {
        return null;
    }
    $found = $store->prepare('SELECT kind, answer FROM queue WHERE id = ? AND device = ?');
    $found->execute([$id, $device]);
    $row = $found->fetch();
    if ($row === false) {
        return null;
    }
    return [
        'kind' => $row['kind'],
        'answer' => $row['answer'] === null ? null : json_decode($row['answer']),
    ];
}

/**
 * The link for the friend hearth kept in answer to item `$id`, made once, as only
 * its hash is kept; a new link stops the one before, and may log out its devices.
 * Null if made before, or for no friend or one revoked since.
 */
function link_made(\PDO $store, string $id, string $kind, object $answer, string $address): ?string
{
    $person = $answer->body->person ?? null;
    $name = $answer->body->name ?? null;
    if (!is_string($person) || !preg_match(FRIEND_ID, $person) || !is_string($name) || strlen($name) > 200) {
        return null;
    }
    $logOut = ($answer->body->devices ?? null) === 'logged_out';
    return whole($store, function () use ($store, $id, $kind, $person, $name, $address, $logOut): ?string {
        $revoked = $store->prepare('SELECT 1 FROM invites WHERE person = ? AND revoked_at IS NOT NULL LIMIT 1');
        $revoked->execute([$person]);
        if ($revoked->fetchColumn() !== false) {
            return null;
        }
        $marked = $store->prepare('UPDATE queue SET linked = 1 WHERE id = ? AND linked = 0');
        $marked->execute([$id]);
        if ($marked->rowCount() !== 1) {
            return null;
        }
        if ($kind === '/api/link') {
            // And their devices logged out, if the owner asked.
            replace_links($store, $person, $logOut);
        }
        return $address . WELCOME_PATH . '?invite=' . make_invite($store, $person, $name, FRIEND_DEVICES);
    });
}

/**
 * What hearth has yet to answer, oldest first; an anonymous gift's person is
 * SOMEONE.
 */
function waiting(\PDO $store): array
{
    $found = $store->query(
        'SELECT id, kind, method, person, language, fields, asked_at FROM queue '
        . 'WHERE answer IS NULL ORDER BY asked_at, seq LIMIT ' . MOST_WAITING
    );
    $items = [];
    foreach ($found as $row) {
        // Kept as an object, so no fields stay {} and not [].
        $fields = json_decode($row['fields'], false, 512, JSON_THROW_ON_ERROR);
        $anonymous = $row['kind'] === GIFT && $row['person'] !== OWNER
            && ($fields->anonymous ?? null) === ANONYMOUSLY;
        $items[] = [
            'id' => $row['id'],
            'kind' => $row['kind'],
            'method' => $row['method'],
            'person' => $anonymous ? SOMEONE : $row['person'],
            'language' => $row['language'],
            'fields' => $fields,
            'at' => (int) $row['asked_at'],
        ];
    }
    return $items;
}

/**
 * Why hearth's turn at the queue cannot be taken, or null: its answers must each be
 * a status and a body, not too big, and its revoked friends ids.
 */
function turn_problem(array $turn): ?string
{
    $answers = $turn['answers'] ?? null;
    if (!is_array($answers)) {
        return 'no answers';
    }
    foreach ($answers as $id => $answer) {
        if (!is_string($id) || !preg_match(QUEUE_ID, $id)) {
            return 'not an item here';
        }
        $status = is_array($answer) ? ($answer['status'] ?? null) : null;
        if (!is_int($status) || $status < 200 || $status > 599 || !array_key_exists('body', $answer)) {
            return 'not an answer';
        }
        if (strlen(json_encode($answer, JSON_THROW_ON_ERROR)) > MOST_ANSWER_BYTES) {
            return 'too big';
        }
    }
    $revoked = $turn['revoked'] ?? [];
    if (!is_array($revoked) || !array_is_list($revoked) || count($revoked) > MOST_REVOKED) {
        return 'no one revoked';
    }
    foreach ($revoked as $person) {
        if (!is_string($person) || !preg_match(FRIEND_ID, $person)) {
            return 'no one here';
        }
    }
    return null;
}

/**
 * Keep hearth's answers, each once. A form's fields go once answered, so what a
 * friend wrote stays only until hearth has it; a gift keeps which it was, and a read
 * its fields, to match it asked again.
 */
function take_answers(\PDO $store, array|object $answers): void
{
    $answered = $store->prepare(
        'UPDATE queue SET answer = ?, answered_at = ?, fields = CASE '
        . "WHEN method != 'POST' THEN fields "
        . "WHEN kind = ? THEN json_object('offering', json_extract(fields, '$.offering')) "
        . "ELSE '{}' END "
        . 'WHERE id = ? AND answer IS NULL'
    );
    foreach ($answers as $id => $answer) {
        $answered->execute([json_encode($answer, JSON_THROW_ON_ERROR), now_ms(), GIFT, $id]);
    }
}

/**
 * Let go of answers ANSWERS_KEPT_FOR_MS old, but a friend's note or gift only once
 * FRIEND_FORMS_COUNTED_FOR_MS old; and of reads unanswered after READS_WAIT_FOR_MS.
 */
function forget_answered(\PDO $store): void
{
    $now = now_ms();
    $friends = implode(', ', array_fill(0, count(FRIEND_KINDS), '?'));
    $forgotten = $store->prepare(
        'DELETE FROM queue WHERE answered_at <= ? '
        . "AND (kind NOT IN ($friends) OR method != 'POST' OR person = ? OR asked_at <= ?)"
    );
    $forgotten->execute([
        $now - ANSWERS_KEPT_FOR_MS,
        ...array_keys(FRIEND_KINDS),
        OWNER,
        $now - FRIEND_FORMS_COUNTED_FOR_MS,
    ]);
    $store->prepare("DELETE FROM queue WHERE method = 'GET' AND answer IS NULL AND asked_at <= ?")
        ->execute([$now - READS_WAIT_FOR_MS]);
}

/**
 * How many of `$kind` the friend `$person` left lately, taken or waiting.
 */
function left_lately(\PDO $store, string $person, string $kind): int
{
    $left = $store->prepare('SELECT COUNT(*) FROM queue WHERE kind = ? AND ' . LEFT_LATELY);
    $left->execute([$kind, $person, now_ms() - FRIEND_FORMS_COUNTED_FOR_MS]);
    return (int) $left->fetchColumn();
}

/**
 * Which of the day's gifts the friend `$person` left lately, by the ids sent.
 *
 * @return list<string>
 */
function gifts_left_lately(\PDO $store, string $person): array
{
    $left = $store->prepare(
        "SELECT json_extract(fields, '$.offering') FROM queue WHERE kind = ? AND " . LEFT_LATELY
    );
    $left->execute([GIFT, $person, now_ms() - FRIEND_FORMS_COUNTED_FOR_MS]);
    return array_values(array_filter($left->fetchAll(\PDO::FETCH_COLUMN), 'is_string'));
}

/**
 * Hearth's turn at the queue, in one transaction: keep its answers, stop revoked
 * friends' links, and say what is waiting, who is watching and what is wanted.
 */
function exchange(array $config, array $turn): array
{
    $store = open_store($config);
    return whole($store, function () use ($store, $turn): array {
        take_answers($store, $turn['answers']);
        forget_answered($store);
        foreach ($turn['revoked'] ?? [] as $person) {
            revoke_person($store, $person);
        }
        return [
            'waiting' => waiting($store),
            'watching' => watching($store),
            'wanted' => wanted($store),
        ];
    });
}

/**
 * Mark the data at `$path` wanted in `$person`'s view, at most every SEEN_EVERY_MS;
 * past MOST_WANTED, the one asked longest ago gives way.
 */
function want(\PDO $store, string $person, string $path): void
{
    whole($store, function () use ($store, $person, $path): void {
        $now = now_ms();
        $asked = $store->prepare('SELECT asked_at FROM wanted WHERE person = ? AND path = ?');
        $asked->execute([$person, $path]);
        $at = $asked->fetchColumn();
        if ($at !== false && $now - (int) $at < SEEN_EVERY_MS) {
            return;
        }
        $store->prepare('INSERT OR REPLACE INTO wanted (person, path, asked_at) VALUES (?, ?, ?)')
            ->execute([$person, $path, $now]);
        $store->prepare(
            'DELETE FROM wanted WHERE person = ? AND rowid NOT IN (SELECT rowid FROM wanted '
            . 'WHERE person = ? ORDER BY asked_at DESC, rowid DESC LIMIT ' . MOST_WANTED . ')'
        )->execute([$person, $person]);
    });
}

/**
 * What is wanted now, each {"person", "path"}, once the stale are let go.
 */
function wanted(\PDO $store): array
{
    $store->prepare('DELETE FROM wanted WHERE asked_at <= ?')->execute([now_ms() - WANTED_FOR_MS]);
    return $store->query('SELECT person, path FROM wanted ORDER BY person, path')->fetchAll();
}

/**
 * Count a try by `$who` (a scrambled address) at something limited: whether it may,
 * under MOST_TRIES in TRIES_COUNTED_FOR_MS. A refused try is not counted, so trying
 * on and on never puts it off.
 */
function tried(\PDO $store, string $who): bool
{
    return whole($store, function () use ($store, $who): bool {
        $now = now_ms();
        $store->prepare('DELETE FROM tries WHERE at <= ?')->execute([$now - TRIES_COUNTED_FOR_MS]);
        $counted = $store->prepare('SELECT COUNT(*) FROM tries WHERE who = ?');
        $counted->execute([$who]);
        if ((int) $counted->fetchColumn() >= MOST_TRIES) {
            return false;
        }
        $store->prepare('INSERT INTO tries (who, at) VALUES (?, ?)')->execute([$who, $now]);
        return true;
    });
}

/**
 * Do `$work` in one transaction, or as part of one already begun: what it returns.
 */
function whole(\PDO $store, callable $work): mixed
{
    if ($store->inTransaction()) {
        return $work();
    }
    $store->beginTransaction();
    try {
        $done = $work();
        $store->commit();
    } catch (\Throwable $error) {
        $store->rollBack();
        throw $error;
    }
    return $done;
}
