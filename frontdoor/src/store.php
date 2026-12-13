<?php

declare(strict_types=1);

/*
 * The front door's own database (SQLite, through PDO), in its data folder, out of
 * the web folder's reach, made the first time it is opened. It holds who may sign in
 * and the devices they have (see signing_in), and the queue: what came in at the
 * door for hearth to do, which hearth fetches and answers (see from_hearth). Each
 * item in the queue is what was asked (one of the app's actions,
 * by the path the app sends it to), by whom (the owner, or a friend by their id,
 * as hearth names them), in which language, with the fields that came with it,
 * and, once hearth has done it, hearth's answer, kept a while for the page that
 * sent it, then let go; a friend's note or gift is kept a day, so the notes and
 * gifts they may leave in a day are counted here before another is taken (see
 * left_lately), and so is which of the day's gifts they left, each of which they may
 * leave once (see gifts_left_lately). A gift a friend leaves anonymously is given to
 * hearth as from someone it does not name, so only the front door knows who left it,
 * for that day. And, for ten minutes each, the tries each network address makes at
 * what is limited, the address kept only scrambled (see tried); and, while someone
 * is looking at one, each month of earlier letters asked for, in whose view (see
 * want), so hearth makes and sends it then and only then.
 *
 * It keeps SQLite's own journal, not a write-ahead log, which needs every reader
 * on the one machine; a web host's storage may be shared between machines.
 */

namespace FrontDoor;

const STORE_FILE = 'store.sqlite3';
// How long a request waits for another's write to the database, in seconds.
const STORE_TIMEOUT = 5;
// What may be queued: the app's actions, by the path the app sends each to (POST),
// with pairing the owner's device ('/api/pair'), which hearth alone can check, as
// it checks every form of the owner's is signed by a device of theirs; and the
// owner's pages' data asked with a search or a question, which only hearth can make
// (GET, READ_KINDS); who may have asked (the owner, as hearth names them, or a
// friend by their id); the most fields an item may have, and the most bytes they
// may take as JSON, as hearth takes the app's forms.
const QUEUE_KINDS = [
    '/api/note', '/api/craft', '/api/hide', '/api/revoke', '/api/gift',
    '/api/invite', '/api/link', '/api/pair',
];
const READ_KINDS = ['/api/note', '/api/friends'];
// What a friend may send, by the path the app sends it to (hearth's FRIEND_ACTIONS):
// a note, or a gift for the willow's hollow; for each, the rule in hearth's shell
// that says how many they may leave in a day (see a_day), and the key of the front
// door's words for when they have left those.
const FRIEND_KINDS = [
    '/api/note' => ['a_day' => 'notes_a_day', 'used_up' => 'written_out'],
    '/api/gift' => ['a_day' => 'gifts_a_day', 'used_up' => 'gifted_out'],
];
// A gift (GIFT) a friend leaves anonymously, as the form says with ANONYMOUSLY (as
// hearth's api/hollow.py reads it), is given to hearth as from SOMEONE (as hearth's
// mail/people.py names whoever it has no name for), so hearth never learns who left
// it.
const GIFT = '/api/gift';
const ANONYMOUSLY = '1';
const SOMEONE = 'someone';
// What the gift a form leaves (its offering) looks like: its id, written the one
// way hearth takes it (as hearth's site/api/shared.py FORM_ID), so each of the day's
// gifts is counted once however it is written (see gifts_left_lately).
const OFFERING_ID = '~^[1-9][0-9]{0,17}$~';
// The owner's forms whose answer, once hearth has kept the friend, the front door
// makes a link for (see link_made): an invite, and a new link for a friend.
const LINK_KINDS = ['/api/invite', '/api/link'];
const OWNER = 'keeper';
const FRIEND_ID = '~^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$~';
const MOST_FIELDS = 5;
const MOST_FIELD_BYTES = 16 * 1024;
// What an item's id looks like (the front door's own, at random, so one made after
// the database is made afresh is never taken for one before); the most items
// hearth is given at once; the most bytes an answer may take as JSON (a page's data
// among them); and how long an answer is kept, in milliseconds.
const QUEUE_ID = '~^[0-9a-f]{32}$~';
const MOST_WAITING = 20;
const MOST_ANSWER_BYTES = 512 * 1024;
const ANSWERS_KEPT_FOR_MS = 60 * 60 * 1000;
// The most items one device may have waiting for hearth's answer at once (see
// enqueue): far more than anyone sends by hand while hearth is away, so whoever
// has a device's login cannot pile up the queue.
const MOST_UNANSWERED = 50;
// How long a page's data asked for with a search or a question is given again from
// the same asking, in milliseconds, as the page asks every two seconds; and the most
// revoked friends hearth may name at a turn.
const READ_AGAIN_FOR_MS = 10 * 1000;
const MOST_REVOKED = 10000;
// How long a page's data asked for with a search or a question waits for hearth,
// unanswered, before it is let go, in milliseconds: the page gives up long before
// (in 15 s), and asks again if it is still open, so none pile up while hearth is
// away.
const READS_WAIT_FOR_MS = 30 * 1000;
// How long a friend's notes and gifts count toward those they may leave in a day, in
// milliseconds, as hearth counts notes: a friend's note or gift is kept that long,
// answered or not, to be counted; and what counts as one they left in that time
// (see left_lately): one they sent, not refused by hearth, which was never left.
const FRIEND_FORMS_COUNTED_FOR_MS = 24 * 60 * 60 * 1000;
const LEFT_LATELY = "method = 'POST' AND person = ? AND asked_at > ? "
    . "AND (answer IS NULL OR json_extract(answer, '$.status') = 200)";
// How many times one network address may try something that is limited (logging
// in with a link, or sending a friend's form: see tried) in TRIES_COUNTED_FOR_MS; each
// try is forgotten that long after it.
const MOST_TRIES = 10;
const TRIES_COUNTED_FOR_MS = 10 * 60 * 1000;
// Whom a month of earlier letters asked for in the public view is wanted for (see
// want): anyone, as it names no one (hearth's sending.py has the same); a month in
// the owner's or a friend's view is wanted for them. How long a month is wanted
// after it was last asked for, in milliseconds, as long as a device counts as
// watching (WATCHING_FOR_MS), as the app asks for its page's data every few seconds
// while it is open, and marked again at most every SEEN_EVERY_MS; and the most
// months one view may have wanted at once (hearth's sending.py has the same), so no
// one can have hearth make more than a few.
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
 * The front door's database, opened, and made first if it is not there yet.
 * Raises PDOException if it cannot be.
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
 * Queue what `$person` asked for (`$kind`, one of QUEUE_KINDS to do, or, with the
 * `$method` GET, one of READ_KINDS to read, the owner's alone) in `$language`, with
 * its `$fields`, for hearth to do, from the device whose token's hash is `$device`,
 * if any, which alone is told hearth's answer: its id. Raises
 * InvalidArgumentException for an item that is not one hearth could be given, and
 * OverflowException if its device has MOST_UNANSWERED waiting already.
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
 * Queue the owner's asking for a page's data with a search or a question (see
 * enqueue, GET), from the device whose token's hash is `$device`: its id, or, if
 * that device asked for the same in the last READ_AGAIN_FOR_MS, that asking's.
 */
function enqueue_read(\PDO $store, string $kind, string $language, array $fields, string $device): string
{
    return whole($store, function () use ($store, $kind, $language, $fields, $device): string {
        $asked = $store->prepare(
            "SELECT id FROM queue WHERE method = 'GET' AND kind = ? AND device = ? "
            . 'AND language = ? AND fields = ? AND asked_at >= ? ORDER BY asked_at DESC LIMIT 1'
        );
        $json = json_encode((object) $fields, JSON_THROW_ON_ERROR);
        $asked->execute([$kind, $device, $language, $json, now_ms() - READ_AGAIN_FOR_MS]);
        $id = $asked->fetchColumn();
        return is_string($id) ? $id : enqueue($store, $kind, OWNER, $language, $fields, 'GET', $device);
    });
}

/**
 * What hearth answered to the item `$id`, for the device whose token's hash is
 * `$device`: null if that device did not ask it (or it is let go); ['answer' =>
 * null] while hearth has not answered; else ['answer' => its answer], as the object
 * hearth sent, so an empty object in it stays one; with the item's kind.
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
 * The link for the friend hearth kept in answer to the item `$id` (one of
 * LINK_KINDS), whose answer is `$answer`: made now, the first time it is asked for,
 * and never again, as only its hash is kept; a new link stops the friend's link
 * before it (see replace_links), and logs out the devices it logged in if the
 * answer's `devices` is "logged_out". Null if it was made before, or the answer names no
 * friend, or one revoked since hearth answered. `$address` is the front door's own.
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
            // Logging out the devices the links before logged in too, if hearth's
            // answer says the owner asked so.
            replace_links($store, $person, $logOut);
        }
        return $address . WELCOME_PATH . '?invite=' . make_invite($store, $person, $name, FRIEND_DEVICES);
    });
}

/**
 * What hearth has yet to answer, oldest first, MOST_WAITING at most: each item's
 * id, kind, how it was asked (POST to do, GET to read), person (SOMEONE, for a gift
 * a friend left anonymously), language, fields, and when it was asked, in
 * milliseconds.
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
 * Why hearth's turn at the queue (`$turn`) cannot be taken, or null if it can: its
 * answers, by item id, each a JSON object with the status it answered with and the
 * body it answered with, as hearth's own page would, and not too big; and the
 * friends whose invites it has revoked, by id.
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
 * Keep hearth's answers (see turn_problem), by item id, each once: an item answered
 * before, or not in the queue (let go already, or never there), is left as it is.
 * They are kept as they came, an object as hearth sent them, so an empty object in
 * one stays one. Once answered, a form lets go of what it said (its fields), so what
 * a friend wrote stays here only until hearth has it; a gift keeps which of the
 * day's it was, as each is left once (see gifts_left_lately). A read keeps its
 * fields, by which asking the same again is matched (see enqueue_read).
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
 * Let go of every item answered ANSWERS_KEPT_FOR_MS ago or more, but a friend's note
 * or gift until it was asked FRIEND_FORMS_COUNTED_FOR_MS ago, so it is counted (see
 * left_lately), with nothing left of what it said by then but a gift's choice (see
 * take_answers); and of every read still unanswered READS_WAIT_FOR_MS after it was
 * asked.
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
 * How many of `$kind` (one of FRIEND_KINDS) the friend `$person` has left at the
 * front door in the last FRIEND_FORMS_COUNTED_FOR_MS: those hearth took, and those it
 * has not answered yet; not those it refused, which were never left.
 */
function left_lately(\PDO $store, string $person, string $kind): int
{
    $left = $store->prepare('SELECT COUNT(*) FROM queue WHERE kind = ? AND ' . LEFT_LATELY);
    $left->execute([$kind, $person, now_ms() - FRIEND_FORMS_COUNTED_FOR_MS]);
    return (int) $left->fetchColumn();
}

/**
 * Which of the day's gifts the friend `$person` has left in the last
 * FRIEND_FORMS_COUNTED_FOR_MS, as left_lately counts them, named or anonymously: the
 * ids the form sent, as text.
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
 * Hearth's turn at the queue (`$turn`, see turn_problem): keep the answers it sent
 * (see take_answers), let go of old ones, stop the links of every friend it names as
 * revoked (see revoke_person), and say what is waiting for it, who is watching
 * (see watching), so it sends each their view, and which months of earlier letters
 * are wanted (see wanted), so it sends those with them; all in one transaction.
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
 * Mark the month of earlier letters at `$path` (see is_month) as wanted in the view
 * of `$person` (ANYONE for the public view's, else OWNER or a friend's id), at most
 * every SEEN_EVERY_MS while it is: not a month more than MOST_WANTED in one view,
 * which waits until one of those is no longer wanted.
 */
function want(\PDO $store, string $person, string $path): void
{
    whole($store, function () use ($store, $person, $path): void {
        $now = now_ms();
        $asked = $store->prepare('SELECT asked_at FROM wanted WHERE person = ? AND path = ?');
        $asked->execute([$person, $path]);
        $at = $asked->fetchColumn();
        $still = $at !== false && (int) $at > $now - WANTED_FOR_MS;
        if ($still && $now - (int) $at < SEEN_EVERY_MS) {
            return;
        }
        if (!$still) {
            $others = $store->prepare('SELECT COUNT(*) FROM wanted WHERE person = ? AND asked_at > ?');
            $others->execute([$person, $now - WANTED_FOR_MS]);
            if ((int) $others->fetchColumn() >= MOST_WANTED) {
                return;
            }
        }
        $store->prepare('INSERT OR REPLACE INTO wanted (person, path, asked_at) VALUES (?, ?, ?)')
            ->execute([$person, $path, $now]);
    });
}

/**
 * The months of earlier letters wanted now (see want), each as {"person", "path"},
 * at most MOST_WANTED in a view; those asked for longer ago than WANTED_FOR_MS are
 * let go first.
 */
function wanted(\PDO $store): array
{
    $store->prepare('DELETE FROM wanted WHERE asked_at <= ?')->execute([now_ms() - WANTED_FOR_MS]);
    return $store->query('SELECT person, path FROM wanted ORDER BY person, path')->fetchAll();
}

/**
 * Count a try by `$who` (a network address, scrambled: see address_key) at something
 * limited, if it may try now: whether it may, as it has tried fewer than MOST_TRIES
 * times in the last TRIES_COUNTED_FOR_MS. A try refused is not counted, so trying
 * on and on does not put off the time it may again. Tries older than that are
 * forgotten first, whoever made them.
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
 * Do `$work` in one transaction on `$store`, committed when it is done, or undone
 * if it throws; inside one already begun, as part of that one. What it returns.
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
