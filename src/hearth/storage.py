"""Juniper's database: SQLite, its schema version in the `user_version` header. Each
migration moves it up one version in one transaction, and is never edited once real
data depends on it.
"""

import dataclasses
import functools
import json
import random
import re
import sqlite3
import types
import typing
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from hearth.errors import HearthError

MIGRATIONS: tuple[str, ...] = (
    # Version 1: a small key/value table for facts about the database itself,
    # the resident's current state, the live feed and short-term memories,
    # the noticeboard and letters, and what it measures and comes to believe.
    """
    CREATE TABLE meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    ) STRICT;
    INSERT INTO meta (key, value)
        VALUES ('created_at', strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now'));

    -- The resident's current state (such as the world and its needs) as JSON, saved
    -- as it changes so everything carries on after a restart.
    CREATE TABLE state (
        name TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL
    ) STRICT;

    -- Everything that happens: what the resident did, noticed and felt. `letter` is
    -- the letter a line came from, if any (reading it, writing it, rereading it), so
    -- hiding the letter takes the line down too (see hiding).
    CREATE TABLE feed (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('did', 'noticed', 'felt')),
        text TEXT NOT NULL,
        letter INTEGER REFERENCES letters (id)
    ) STRICT;
    CREATE INDEX feed_by_time ON feed (at);
    CREATE INDEX feed_by_letter ON feed (letter) WHERE letter IS NOT NULL;

    -- Memories, short-term until kept. Strength fades from touched_at (when it was
    -- made, last happened again, or last recalled); `place` is the internal key of
    -- where it happened, used as a cue for recall and never shown.
    -- `person` is the internal key of who a memory is about, if anyone ('keeper', or
    -- a person's id, see people), also a cue for recall and never shown. `letter`
    -- is the letter it came from, if any, so hiding the letter makes the resident
    -- forget it (see hiding).
    -- The same thing happening again strengthens the memory it already has: `at` is
    -- when it first happened, `last_at` when it last did, and `times` how often.
    -- `mood` is how the resident felt the last time it happened, from 0 (grumpy) to 1
    -- (cheerful), if known.
    -- `recall_days` counts the days something reminded the resident of it (shared
    -- words, or a person), each day once (days begin at 4 am); `reminded_at` is when
    -- that last happened. Being somewhere brings back a place's memories too, but
    -- that does not count: it happens every day.
    -- `kept_at` is when a memory became long-term (kept in nightly reflection, or
    -- recalled on different days); it is NULL while the memory is short-term.
    -- `gist` is the few words a kept memory faded to its floor is half remembered as,
    -- once reflection has put it so. `first_of` is 'person' or 'place' for the first
    -- memory of its person, or else of its place, which kept has a higher floor.
    CREATE TABLE memories (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        last_at TEXT NOT NULL,
        times INTEGER NOT NULL DEFAULT 1 CHECK (times >= 1),
        place TEXT NOT NULL,
        person TEXT,
        letter INTEGER REFERENCES letters (id),
        text TEXT NOT NULL,
        strength REAL NOT NULL CHECK (strength BETWEEN 0 AND 1),
        mood REAL CHECK (mood BETWEEN 0 AND 1),
        touched_at TEXT NOT NULL,
        recalled_at TEXT,
        recall_days INTEGER NOT NULL DEFAULT 0,
        reminded_at TEXT,
        kept_at TEXT,
        gist TEXT,
        first_of TEXT CHECK (first_of IN ('person', 'place'))
    ) STRICT;
    CREATE INDEX memories_by_time ON memories (at);
    CREATE INDEX memories_by_last_time ON memories (last_at);
    CREATE INDEX memories_by_place ON memories (place, touched_at);
    CREATE INDEX memories_by_person ON memories (person, touched_at);
    CREATE INDEX memories_by_letter ON memories (letter) WHERE letter IS NOT NULL;
    -- For what was touched lately, the kept ones alone, and the same thing happening
    -- again at the same place.
    CREATE INDEX memories_by_touch ON memories (touched_at);
    CREATE INDEX memories_kept ON memories (kept_at) WHERE kept_at IS NOT NULL;
    CREATE INDEX memories_by_place_and_text ON memories (place, text);

    -- The noticeboard: wishes and questions the resident pins up. Pins that come
    -- down are kept, with when they came down.
    CREATE TABLE wishes (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('wish', 'question')),
        text TEXT NOT NULL,
        answered_at TEXT,
        taken_down_at TEXT
    ) STRICT;

    -- The people who may write to the resident, besides the owner, who has no row
    -- here and whose internal key is always 'keeper' (see people). `id` is a UUID,
    -- internal and never shown; `username` is the name they chose, as they typed
    -- it, which is how the resident and everyone else know them; `folded` is the
    -- same name as names are compared (lowercase, letters and digits only), so no
    -- two can share one. `revoked_at` is when the owner revoked their invite, for
    -- good, if they have.
    CREATE TABLE people (
        id TEXT PRIMARY KEY,
        username TEXT NOT NULL,
        folded TEXT NOT NULL UNIQUE,
        came_at TEXT NOT NULL,
        revoked_at TEXT
    ) STRICT;

    -- Letters between people and the resident: notes left for it, and its replies.
    -- `person` is an internal key such as 'keeper', or a person's id (see people),
    -- never shown. `about_wish` is the pin on the noticeboard a letter answers, if
    -- any. `screening` is where a note to the resident stands (see screening): the
    -- owner's pass at once; a friend's waits to be checked, then passes or is
    -- discarded: its text wiped, the note kept, so it still counts toward the notes
    -- they may leave in a day. It is NULL for the resident's own letters.
    -- `screened_at` is when its screening last changed.
    -- `answered_by` is the reply that answered a note. `hidden_at` is when the owner
    -- took a letter down, for good: it is kept, but never read or shown again
    -- (see hiding).
    CREATE TABLE letters (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        person TEXT NOT NULL,
        direction TEXT NOT NULL CHECK (direction IN ('to resident', 'from resident')),
        text TEXT NOT NULL,
        in_reply_to INTEGER REFERENCES letters (id),
        about_wish INTEGER REFERENCES wishes (id),
        read_at TEXT,
        answered_at TEXT,
        answered_by INTEGER REFERENCES letters (id),
        hidden_at TEXT,
        screening TEXT CHECK (screening IN ('waiting', 'passed', 'discarded')),
        screened_at TEXT,
        CHECK ((screening IS NULL) = (direction = 'from resident'))
    ) STRICT;
    CREATE INDEX letters_by_person ON letters (person, at);
    CREATE INDEX letters_by_screening ON letters (screening, at);

    -- What each finished activity did to the resident: its mood and needs before and
    -- after. `skill` is the craft it practiced, if any; needs are JSON.
    -- `mood_if_idle` is the mood it would have ended with had it done nothing for the
    -- same time; comparing with that, not with mood_before, is what is fair.
    CREATE TABLE measurements (
        id INTEGER PRIMARY KEY,
        started_at TEXT NOT NULL,
        at TEXT NOT NULL,
        activity TEXT NOT NULL,
        skill TEXT,
        mood_before REAL NOT NULL,
        mood_after REAL NOT NULL,
        mood_if_idle REAL NOT NULL,
        needs_before TEXT NOT NULL,
        needs_after TEXT NOT NULL
    ) STRICT;
    CREATE INDEX measurements_by_activity ON measurements (activity, at);
    -- For a day's measurements: time spent, lifts and needs.
    CREATE INDEX measurements_by_time ON measurements (at);

    -- What the resident has come to believe about its activities, formed in nightly
    -- reflection and kept only while the measurements bear it out.
    CREATE TABLE beliefs (
        id INTEGER PRIMARY KEY,
        text TEXT NOT NULL,
        activity TEXT NOT NULL,
        effect TEXT NOT NULL CHECK (effect IN ('lifts', 'lowers')),
        formed_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        dropped_at TEXT
    ) STRICT;

    -- The lines of who the resident is: the owner's, written in once from the lines
    -- file when the database is new, and those the resident has written about itself
    -- in nightly reflection. `given` is the owner's words as they gave a line (NULL
    -- for one of the resident's own), and a `locked` line of theirs is never changed.
    -- A line is borne out on a night when the resident quotes something from that day
    -- that shows it: `evidence` is the latest quote (empty for an owner's line it has
    -- never reworded, and for one it let go of, the quote that showed it no longer
    -- fit), `borne_out_at` when that was, and `nights` how many nights in all. Lines
    -- it lets go of, or that go too long without being borne out, get a `dropped_at`
    -- and are never deleted.
    CREATE TABLE character_lines (
        id INTEGER PRIMARY KEY,
        text TEXT NOT NULL,
        evidence TEXT NOT NULL,
        given TEXT,
        locked INTEGER NOT NULL DEFAULT 0 CHECK (locked IN (0, 1)),
        formed_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        borne_out_at TEXT NOT NULL,
        nights INTEGER NOT NULL DEFAULT 1,
        dropped_at TEXT,
        CHECK (locked = 0 OR given IS NOT NULL)
    ) STRICT;

    -- What each night's reflection made of its day: `day` is the reflection day
    -- (YYYY-MM-DD, days beginning at 4 am), `summary` the day in the resident's own
    -- words (empty if it gave none), and `notes` the notes it left itself for the
    -- next day, as a JSON list.
    CREATE TABLE nights (
        day TEXT PRIMARY KEY,
        at TEXT NOT NULL,
        summary TEXT NOT NULL,
        notes TEXT NOT NULL
    ) STRICT;

    -- Things the resident has come across (see finds): `name` names the find and
    -- `text` is how coming across it reads, as listed in content/finds.toml or, when
    -- `made_up`, as the model made it up; `place` is the internal key of where it was
    -- found, never shown. An object is 'held' until the resident keeps it ('kept') or
    -- puts it back ('left'), at `decided_at`; one let go from the shelf to make room
    -- is put back too. A sight is only 'seen'. `looked_at` is when it last looked
    -- over something it kept. A broken object says what is wrong with it (`wrong`);
    -- one taken to the workshop's shelf of half-mended things is 'mending' there
    -- (see mending) until it is mended, and kept, or put in storage ('stored').
    -- A gift (see gifts) is an object someone left in the willow's hollow by the
    -- stream, from one of the day's offerings: `gift` is its kind (NULL for anything
    -- else), and `given_by` the internal key of who left it ('keeper', or a
    -- person's id, see people; NULL when it was left anonymously), never shown. It
    -- is 'waiting' in the hollow, from `at`, until the resident takes it out; then
    -- it is held as anything it finds is, and food is 'eaten' or put back (turned
    -- down), never kept. Only something to mend, and every one, says what is wrong
    -- with it.
    CREATE TABLE finds (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        place TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('object', 'sight')),
        text TEXT NOT NULL,
        wrong TEXT CHECK (wrong IS NULL OR kind = 'object'),
        made_up INTEGER NOT NULL CHECK (made_up IN (0, 1)),
        at TEXT NOT NULL,
        status TEXT NOT NULL CHECK (
            status IN (
                'waiting', 'held', 'kept', 'left', 'seen', 'mending', 'stored', 'eaten'
            )
        ),
        decided_at TEXT,
        looked_at TEXT,
        gift TEXT CHECK (gift IN ('food', 'trinket', 'mend')),
        given_by TEXT,
        CHECK (status NOT IN ('mending', 'stored') OR wrong IS NOT NULL),
        CHECK (gift IS NULL OR kind = 'object'),
        CHECK (gift IS NULL OR (gift = 'mend') = (wrong IS NOT NULL)),
        CHECK (
            gift IS NOT NULL OR (given_by IS NULL AND status NOT IN ('waiting', 'eaten'))
        ),
        CHECK (status != 'eaten' OR gift IS 'food'),
        CHECK (gift IS NOT 'food' OR status IN ('waiting', 'held', 'left', 'eaten'))
    ) STRICT;
    CREATE INDEX finds_by_name ON finds (name, at);

    -- The workshop's shelf of half-mended things (see mending): each broken find
    -- the resident put on it (`find`, whose status says where it is now), how many
    -- goes at the workbench mending it takes (`goes`) and how many it has had, its
    -- note on the latest, whether it chose it to work on next, and when it went on
    -- the shelf and was mended.
    CREATE TABLE mending (
        find INTEGER PRIMARY KEY REFERENCES finds (id),
        goes INTEGER NOT NULL CHECK (goes >= 1),
        had INTEGER NOT NULL DEFAULT 0,
        note TEXT,
        chosen INTEGER NOT NULL DEFAULT 0 CHECK (chosen IN (0, 1)),
        shelved_at TEXT NOT NULL,
        mended_at TEXT,
        CHECK (had BETWEEN 0 AND goes),
        CHECK ((mended_at IS NULL) = (had < goes))
    ) STRICT;

    -- Two things on the shelf to start with, there before the resident's first day
    -- in the town. Made up for it here, not listed in content/finds.toml, so marked
    -- made up, and translated as the model's finds are.
    INSERT INTO finds (name, place, kind, text, wrong, made_up, at, status, decided_at)
    VALUES
        (
            'a little brass music box', 'workshop', 'object',
            'a little brass music box at the back of the crates',
            'it plays three notes and stops', 1,
            '1999-12-31T00:00:00+00:00', 'mending', '1999-12-31T00:00:00+00:00'
        ),
        (
            'an umbrella', 'workshop', 'object',
            'an umbrella hooked over the end of the workbench',
            'two of its ribs are bent', 1,
            '1999-12-31T00:00:00+00:00', 'mending', '1999-12-31T00:00:00+00:00'
        );
    INSERT INTO mending (find, goes, shelved_at)
        SELECT id, CASE name WHEN 'an umbrella' THEN 2 ELSE 3 END, at
        FROM finds WHERE status = 'mending';

    -- The gifts offered on each real day (see gifts), to leave in the willow's
    -- hollow: each giver's own, two of each kind, made up by the model (`made_up`)
    -- or listed in content/gifts.toml, at `at`. `giver` is the internal key of whom
    -- they are offered to ('keeper', or a person's id, see people), never shown;
    -- `day` is the real day they are offered on; `name`, `text` and `wrong` are as a
    -- find's, and only something to mend, and every one, says what is wrong with
    -- it. Leaving one makes a gift in finds.
    CREATE TABLE offerings (
        id INTEGER PRIMARY KEY,
        giver TEXT NOT NULL,
        day TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('food', 'trinket', 'mend')),
        name TEXT NOT NULL,
        text TEXT NOT NULL,
        wrong TEXT CHECK ((kind = 'mend') = (wrong IS NOT NULL)),
        made_up INTEGER NOT NULL CHECK (made_up IN (0, 1)),
        at TEXT NOT NULL,
        UNIQUE (giver, day, name)
    ) STRICT;

    -- Who left which offering, and when (see gifts), so each giver leaves each of
    -- their day's offerings once. `giver` is an internal key ('keeper', see people),
    -- never shown. Kept apart from the gift in finds, which says no one when it was
    -- left anonymously, so an anonymous gift stays anonymous.
    CREATE TABLE offerings_left (
        offering INTEGER NOT NULL REFERENCES offerings (id),
        giver TEXT NOT NULL,
        at TEXT NOT NULL,
        PRIMARY KEY (offering, giver)
    ) STRICT;

    -- The ideas the big model thinks up once a real day (see gifts), from which
    -- each giver's gifts that day are made: a few of its `examples` (a JSON object
    -- of names by kind) and `themes` (a JSON list) are dealt out to each set in
    -- turn, so no two sets are made from quite the same. Made at `at`; never shown.
    CREATE TABLE gift_ideas (
        day TEXT PRIMARY KEY,
        examples TEXT NOT NULL,
        themes TEXT NOT NULL,
        at TEXT NOT NULL
    ) STRICT;

    -- What the resident is in the middle of: projects, questions and promises, opened
    -- in nightly reflection. `person` is the internal key of whom a promise is to
    -- ('keeper', or a person's id, see people; NULL for a promise to itself, and
    -- for the other kinds), never shown; `craft` is the craft a project belongs to,
    -- if any. A thread is moved on on a night when it quotes something from that day
    -- that shows it: `evidence` is the latest
    -- quote, `moved_at` when that was, and `nights` how many nights in all.
    -- `closed_at` and `outcome` say how it ended; nothing is deleted.
    CREATE TABLE threads (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('project', 'question', 'promise')),
        person TEXT,
        craft TEXT,
        text TEXT NOT NULL,
        evidence TEXT NOT NULL,
        opened_at TEXT NOT NULL,
        moved_at TEXT NOT NULL,
        nights INTEGER NOT NULL DEFAULT 1,
        closed_at TEXT,
        outcome TEXT CHECK (outcome IN ('done', 'given up', 'drifted'))
    ) STRICT;

    -- Memories linked to the threads they belong to (the day's memories a night's
    -- reflection quoted to open or move a thread on), so moving the thread on brings
    -- them back.
    CREATE TABLE thread_memories (
        thread INTEGER NOT NULL REFERENCES threads (id),
        memory INTEGER NOT NULL REFERENCES memories (id),
        PRIMARY KEY (thread, memory)
    ) STRICT;

    -- What the resident is into: interests it found itself in nightly reflection,
    -- or that its identity file gave it to start with (`given` is 1 for those).
    -- Interests it lets go of, or that fade away, get a `dropped_at` and are never
    -- deleted. `faded_on` is the reflection day (YYYY-MM-DD) an interest was set
    -- fading because the resident had been too tired for days to keep it up; feeding
    -- it again clears it. `mastered_at` is when it was mastered, once enough of its
    -- work about it went out into the world (see works' `went_out`), kept for good.
    CREATE TABLE interests (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        given INTEGER NOT NULL DEFAULT 0 CHECK (given IN (0, 1)),
        formed_at TEXT NOT NULL,
        dropped_at TEXT,
        faded_on TEXT,
        mastered_at TEXT
    ) STRICT;

    -- One row for each night an interest was fed: `day` is the reflection day
    -- (YYYY-MM-DD), and `evidence` the quote from that day that showed it.
    -- `activity` is the activity that fed it, if one did, and `lift` how much that
    -- activity's goes that day changed its mood against doing nothing (see growth).
    CREATE TABLE interest_feeds (
        interest INTEGER NOT NULL REFERENCES interests (id),
        day TEXT NOT NULL,
        evidence TEXT NOT NULL,
        activity TEXT,
        lift REAL,
        PRIMARY KEY (interest, day)
    ) STRICT;

    -- Chores that run down with time unless tended (see the town's chores), by their
    -- key: when each was last tended, and when it running out was noted, if it has
    -- run out since.
    CREATE TABLE chores (
        chore TEXT PRIMARY KEY,
        tended_at TEXT NOT NULL,
        out_noted_at TEXT
    ) STRICT;

    -- Crafts the resident asked to learn, in nightly reflection, and the owner's
    -- answers. `place` is the internal key of where it practices one, never shown.
    -- `answer` is NULL while the ask waits, then 'yes' or 'no' (at `answered_at`);
    -- `told_at` is when the resident heard the answer. `archived_at` is when a craft
    -- of its own was set aside for going unpracticed; NULL while it is in use.
    -- `taken_up_at` is when it was last taken up again after being set aside, if
    -- ever, from which it has a while before it can be set aside again.
    CREATE TABLE crafts (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        place TEXT NOT NULL,
        reason TEXT NOT NULL,
        evidence TEXT NOT NULL,
        asked_at TEXT NOT NULL,
        answer TEXT CHECK (answer IN ('yes', 'no')),
        answered_at TEXT,
        told_at TEXT,
        archived_at TEXT,
        taken_up_at TEXT
    ) STRICT;

    -- What the resident has worked out about each craft (see knowhow): short tips,
    -- each with the evidence from its day. `hazy` is 1 while a tip is hazy after a
    -- rusty return; `dropped_at` is when it let a tip go.
    CREATE TABLE know_how (
        id INTEGER PRIMARY KEY,
        craft TEXT NOT NULL,
        text TEXT NOT NULL,
        evidence TEXT NOT NULL,
        formed_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        hazy INTEGER NOT NULL DEFAULT 0 CHECK (hazy IN (0, 1)),
        dropped_at TEXT
    ) STRICT;
    CREATE INDEX know_how_by_craft ON know_how (craft, dropped_at);

    -- How the resident stands at each craft it has had a go at (see practice):
    -- `credit` is its credited goes, which set its level, `goes` how many it really
    -- had, and `peak` the credit it is working back up to after going rusty (0 when
    -- it is not).
    CREATE TABLE practice (
        craft TEXT PRIMARY KEY,
        credit REAL NOT NULL CHECK (credit >= 0),
        goes INTEGER NOT NULL CHECK (goes >= 0),
        last_go_at TEXT NOT NULL,
        peak REAL NOT NULL DEFAULT 0
    ) STRICT;

    -- The short note the resident writes itself after a go at a craft that leaves
    -- no written work of its own.
    CREATE TABLE practice_notes (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        craft TEXT NOT NULL,
        text TEXT NOT NULL
    ) STRICT;
    CREATE INDEX practice_notes_by_craft ON practice_notes (craft, at);

    -- What the resident has said about itself in its own writing, settled in nightly
    -- reflection so it says the same next time (see settled): `about` is what it is
    -- about, in a word or two, and `evidence` the quote from its own words that
    -- showed it. Saying something new about the same thing replaces a statement:
    -- `replaced_at` is when, and the old one is kept.
    CREATE TABLE settled (
        id INTEGER PRIMARY KEY,
        about TEXT NOT NULL,
        text TEXT NOT NULL,
        evidence TEXT NOT NULL,
        said_at TEXT NOT NULL,
        replaced_at TEXT
    ) STRICT;

    -- What was on the resident's mind each day (see views): a place, craft or
    -- interest its own words named that day, by internal key, with the first
    -- sentence that named it. `day` is the reflection day (YYYY-MM-DD).
    CREATE TABLE on_mind (
        subject TEXT NOT NULL,
        day TEXT NOT NULL,
        said TEXT NOT NULL,
        PRIMARY KEY (day, subject)
    ) STRICT;

    -- What the resident thinks of a place, craft or interest (see views): `name`
    -- is how the subject was named when the view formed, `evidence` the quote from
    -- what it said, and `firmness` how firm the view was on `held_on`, the last day
    -- its subject was on its mind. A view that ends is kept: `ended` says how
    -- (changed, with `why`, or lapsed) and `ended_at` when.
    CREATE TABLE views (
        id INTEGER PRIMARY KEY,
        subject TEXT NOT NULL,
        name TEXT NOT NULL,
        text TEXT NOT NULL,
        evidence TEXT NOT NULL,
        firmness REAL NOT NULL CHECK (firmness > 0 AND firmness <= 1),
        formed_at TEXT NOT NULL,
        held_on TEXT NOT NULL,
        ended TEXT CHECK (ended IN ('changed', 'lapsed')),
        ended_at TEXT,
        why TEXT
    ) STRICT;

    -- Every choice of what to do next (see thoughts): what the resident considered,
    -- the moves it chose (a JSON list of their labels) and why, and which mind made
    -- the choice: a model, by its name, or 'autopilot' or 'scripted'. `place` is the
    -- internal key of where it was, never shown.
    CREATE TABLE thoughts (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        place TEXT NOT NULL,
        consider TEXT NOT NULL,
        moves TEXT NOT NULL,
        because TEXT NOT NULL,
        made_by TEXT NOT NULL CHECK (made_by <> '')
    ) STRICT;
    CREATE INDEX thoughts_by_time ON thoughts (at);

    -- Every time it sat at the old terminal (see lookups): what about (`kind`, and
    -- `topic` as it read then; `key` is the internal id of the question or
    -- interest, never shown), how it went (`outcome`: it found something, thought
    -- better of it, or the terminal only hummed), what it found, if it did, where it
    -- read it (`sources`, a JSON list of {title, url}), and how many searches and
    -- pages it took.
    CREATE TABLE lookups (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('question', 'interest')),
        key TEXT NOT NULL,
        topic TEXT NOT NULL,
        outcome TEXT NOT NULL CHECK (outcome IN ('found', 'declined', 'hummed')),
        text TEXT CHECK ((text IS NOT NULL) = (outcome = 'found')),
        sources TEXT NOT NULL,
        searches INTEGER NOT NULL CHECK (searches >= 0),
        pages INTEGER NOT NULL CHECK (pages >= 0)
    ) STRICT;
    CREATE INDEX lookups_by_time ON lookups (at);
    CREATE INDEX lookups_by_key ON lookups (kind, key, at);

    -- What the pages show, in each of their languages (see translations): a text as
    -- it was written (`source`), and the same text in `language`, which is the
    -- source itself in the language it was written in. Each text, each language,
    -- once.
    CREATE TABLE translations (
        source TEXT NOT NULL,
        language TEXT NOT NULL,
        text TEXT NOT NULL,
        at TEXT NOT NULL,
        PRIMARY KEY (source, language)
    ) STRICT;

    -- Texts the translator could not translate yet, how often it has tried, and
    -- when it last did, so a text that keeps failing is let be.
    CREATE TABLE translation_tries (
        source TEXT PRIMARY KEY,
        tries INTEGER NOT NULL CHECK (tries > 0),
        last_at TEXT NOT NULL
    ) STRICT;

    -- What the pages show that waits to be translated (see translations.track): each
    -- text, once for each kind of text it is shown as, with when it was last written.
    -- Triggers hearth makes at each start keep it up to date as texts are written,
    -- changed and deleted, so finding what waits never reads every table.
    CREATE TABLE untranslated (
        source TEXT NOT NULL,
        kind TEXT NOT NULL,
        at TEXT NOT NULL,
        PRIMARY KEY (source, kind)
    ) STRICT;
    CREATE INDEX untranslated_by_time ON untranslated (at);

    -- What came in at the front door that hearth has done (see frontdoor.queue):
    -- each item by the front door's own id for it, with hearth's answer (as JSON),
    -- when it was done, and when the front door took the answer (none while it is
    -- still to be sent).
    CREATE TABLE front_door_answers (
        id TEXT PRIMARY KEY,
        answer TEXT NOT NULL,
        done_at TEXT NOT NULL,
        delivered_at TEXT
    ) STRICT;
    CREATE INDEX front_door_answers_by_delivery ON front_door_answers (delivered_at);

    -- The owner's devices at the front door (see frontdoor.devices): each with the
    -- name the owner gave it, the code it is to be paired with while that waits to
    -- be typed in, then, once paired, the public key its signatures are checked
    -- with in its place, when that code was made, when it was paired, and when it
    -- last signed a form.
    CREATE TABLE owner_devices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE,
        code TEXT UNIQUE,
        key TEXT,
        made_at TEXT NOT NULL,
        paired_at TEXT,
        used_at TEXT,
        CHECK ((code IS NULL) = (key IS NOT NULL)),
        CHECK ((key IS NULL) = (paired_at IS NULL))
    ) STRICT;

    -- The one-time numbers the owner's devices signed their forms with, kept while
    -- a form signed then could still be taken, so none is taken twice.
    CREATE TABLE device_nonces (
        device INTEGER NOT NULL REFERENCES owner_devices (id) ON DELETE CASCADE,
        nonce TEXT NOT NULL,
        signed_at TEXT NOT NULL,
        PRIMARY KEY (device, nonce)
    ) STRICT;
    CREATE INDEX device_nonces_by_time ON device_nonces (signed_at);

    -- The resident's serials, written a part at a time (see making.works): each
    -- with its title and form, the summary of it so far, when it began and when it
    -- was last written (town time), and, once it ended, when and how: finished,
    -- put down, or let go after it went untouched too long.
    CREATE TABLE serials (
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        form TEXT NOT NULL,
        summary TEXT NOT NULL,
        started_at TEXT NOT NULL,
        written_at TEXT NOT NULL,
        ended_at TEXT,
        ended TEXT CHECK (ended IN ('finished', 'put down', 'let go')),
        CHECK ((ended_at IS NULL) = (ended IS NULL))
    ) STRICT;

    -- The folders of the gallery's cabinet, which the resident names and arranges
    -- its writing in (see making.cabinet): each by its name, at the top of the
    -- cabinet or inside one there (`inside`), never deeper, and when it was made.
    CREATE TABLE folders (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL CHECK (length(name) >= 1),
        inside INTEGER REFERENCES folders (id),
        made_at TEXT NOT NULL
    ) STRICT;

    -- What the resident makes (see making.works): each work, of a kind
    -- ('writing', 'painting' or 'music'), in the form it chose ("a poem"), with its
    -- title and its text (a painting's, for a painting: see making.paintings; a
    -- tune's, for music: see making.tunes), when and where it made it (town time),
    -- for a part of a serial, which serial and which part, and for a painting, its
    -- subject, in a few words. A painting or a tune may be shown at the gallery, in
    -- a numbered place (`slot`), one work to each: a painting in a frame (from 1,
    -- left to right, up to making.works' FRAMES; none, in art storage), a tune in
    -- the jukebox (from 1 up to making.tunes' IN_JUKEBOX; none, in the record
    -- crate). Only writing comes in serials, and writing is never in a slot. A tune
    -- may be a reworking of one of its own:
    -- the version it reworks (`before`), each version reworked at most once, so a
    -- tune's versions run in a line, and how many times the tune has been reworked
    -- with it (from 1 up to making.tunes' MOST_REWORKINGS; 0 for a tune made up
    -- new). Writing is kept in the gallery's
    -- cabinet, loose or filed in one of its folders (`folder`), or taken out to the
    -- archive (`archived`, never in a folder); a serial's parts are all kept
    -- together. A work may be about one of the resident's interests (`interest`,
    -- as it said when it made it), and `went_out` is 1 once it has gone out into
    -- the world, which it stays: writing as it is made, into the cabinet, and a
    -- painting or a tune once it has been in a frame or the jukebox (see interests'
    -- `mastered_at`).
    CREATE TABLE works (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('writing', 'painting', 'music')),
        form TEXT NOT NULL,
        title TEXT NOT NULL,
        body TEXT NOT NULL,
        made_at TEXT NOT NULL,
        place TEXT NOT NULL,
        serial INTEGER REFERENCES serials (id),
        part INTEGER CHECK (part > 0),
        subject TEXT,
        slot INTEGER CHECK (slot > 0),
        before INTEGER UNIQUE REFERENCES works (id),
        reworked INTEGER NOT NULL DEFAULT 0 CHECK (reworked >= 0),
        folder INTEGER REFERENCES folders (id),
        archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
        interest INTEGER REFERENCES interests (id),
        went_out INTEGER NOT NULL DEFAULT 0 CHECK (went_out IN (0, 1)),
        CHECK ((serial IS NULL) = (part IS NULL)),
        CHECK (kind = 'writing' OR serial IS NULL),
        CHECK ((kind = 'painting') = (subject IS NOT NULL)),
        CHECK (slot IS NULL OR kind IN ('painting', 'music')),
        CHECK (kind = 'music' OR before IS NULL),
        CHECK ((before IS NULL) = (reworked = 0)),
        CHECK (kind = 'writing' OR (folder IS NULL AND archived = 0)),
        CHECK (archived = 0 OR folder IS NULL),
        UNIQUE (serial, part),
        UNIQUE (kind, slot)
    ) STRICT;
    CREATE INDEX works_by_time ON works (made_at);

    -- Each go the resident has had at making something of its own (see
    -- making.works): at the desk ('writing'), the easel ('painting') or the
    -- keyboard ('music'), and when (town time), kept or not, as each costs; what its
    -- limits a day count.
    CREATE TABLE making_goes (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('writing', 'painting', 'music')),
        at TEXT NOT NULL
    ) STRICT;
    CREATE INDEX making_goes_by_time ON making_goes (kind, at);

    -- How the resident stands with each book on the den's bookshelf it has opened
    -- (see reading.books), by the book's key: its bookmark (how far into the book's
    -- text it has read), whether it is reading it, put it down or finished it,
    -- when it began it and last read it (town time), and how many times it has
    -- finished it.
    CREATE TABLE bookmarks (
        book TEXT PRIMARY KEY,
        place INTEGER NOT NULL CHECK (place >= 0),
        status TEXT NOT NULL CHECK (status IN ('reading', 'put down', 'finished')),
        started_at TEXT NOT NULL,
        read_at TEXT NOT NULL,
        finished INTEGER NOT NULL DEFAULT 0 CHECK (finished >= 0)
    ) STRICT;

    -- Each sitting with a book (see reading.books): which book, from where to
    -- where in its text, what struck the resident, and when (town time).
    CREATE TABLE readings (
        id INTEGER PRIMARY KEY,
        book TEXT NOT NULL,
        start INTEGER NOT NULL CHECK (start >= 0),
        end INTEGER NOT NULL,
        struck TEXT NOT NULL,
        read_at TEXT NOT NULL,
        CHECK (end > start)
    ) STRICT;
    CREATE INDEX readings_by_time ON readings (read_at);

    -- The resident's notebook (see reading.books): each line it loved and copied
    -- out, word for word, from the pages of a sitting, with when (town time).
    CREATE TABLE notebook (
        id INTEGER PRIMARY KEY,
        book TEXT NOT NULL,
        line TEXT NOT NULL,
        copied_at TEXT NOT NULL,
        reading INTEGER NOT NULL REFERENCES readings (id)
    ) STRICT;
    """,
    # Version 2: letters go in conversations, each between the resident and one
    # person (see mail.letters).
    """
    -- `conversation` is the first letter of the conversation a letter is in.
    ALTER TABLE letters ADD COLUMN conversation INTEGER REFERENCES letters (id);

    -- The letters from before: each reply, with the notes it answered, is one
    -- conversation.
    UPDATE letters SET conversation = (
        SELECT MIN(note.id) FROM letters AS note WHERE note.answered_by = letters.id
    )
    WHERE direction = 'from resident';
    UPDATE letters SET conversation = (
        SELECT MIN(note.id) FROM letters AS note
        WHERE note.answered_by = letters.answered_by
    )
    WHERE direction = 'to resident' AND answered_by IS NOT NULL;
    -- A note not answered yet answering a pin begins one of its own; a person's
    -- other notes not answered yet are one together.
    UPDATE letters SET conversation = id
    WHERE direction = 'to resident' AND answered_by IS NULL
        AND about_wish IS NOT NULL;
    UPDATE letters SET conversation = (
        SELECT MIN(note.id) FROM letters AS note
        WHERE note.person = letters.person AND note.direction = 'to resident'
            AND note.answered_by IS NULL AND note.about_wish IS NULL
    )
    WHERE direction = 'to resident' AND answered_by IS NULL
        AND about_wish IS NULL;
    -- Anything left: a reply with none of its notes, with the note it answered.
    UPDATE letters SET conversation = coalesce(in_reply_to, id)
    WHERE conversation IS NULL;

    CREATE INDEX letters_by_conversation ON letters (conversation, at);
    """,
    # Version 3: the feed's "did" lines by their words, so a first time is found fast.
    """
    CREATE INDEX feed_done ON feed (text) WHERE kind = 'did';
    """,
)

SCHEMA_VERSION = len(MIGRATIONS)

# The prefix of triggers hearth makes at each start (see translations.track); they
# are dropped before an upgrade, so none stands in a rebuilt table's way.
MADE_TRIGGERS = "made_"

# Every table the migrations create, to check a database really has them.
TABLES = frozenset(
    name for script in MIGRATIONS for name in re.findall(r"CREATE TABLE (\w+)", script)
)


class StorageError(HearthError):
    """The database cannot be opened or brought up to date."""


def connect(path: Path, backups: Path | None = None) -> sqlite3.Connection:
    """Open the database, made or upgraded as needed, with a copy kept in `backups`
    before an upgrade. It is in autocommit mode, so a read never goes stale; write
    inside `transaction`."""
    conn = sqlite3.connect(path, autocommit=True)
    try:
        # These settings cannot change inside a transaction, so they come first.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        # What is deleted is overwritten, not left in free space a copy would take.
        conn.execute("PRAGMA secure_delete = ON")
        _migrate(conn, backups)
        _check_tables(conn, path)
    except BaseException:
        conn.close()
        raise
    conn.row_factory = sqlite3.Row
    return conn


def _check_tables(conn: sqlite3.Connection, path: Path) -> None:
    """Refuse a database that says it is up to date but is missing tables."""
    present = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    missing = sorted(TABLES - present)
    if missing:
        raise StorageError(
            f"The database at {path} is missing tables this version of hearth needs "
            f"({', '.join(missing)}). It may be from an earlier version of hearth. "
            "A fresh database fixes this, but starting fresh loses what is in it."
        )


# A transaction inside another is this savepoint; one name serves at any depth.
SAVEPOINT = "inside"


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[None]:
    """Writes that go in together or not at all. The outermost takes the write lock
    at once (BEGIN IMMEDIATE), so what it reads is what it writes on; one inside
    another is a savepoint, so several tables' writes make one transaction."""
    inside = conn.in_transaction
    conn.execute(f"SAVEPOINT {SAVEPOINT}" if inside else "BEGIN IMMEDIATE")
    try:
        yield
        conn.execute(f"RELEASE {SAVEPOINT}" if inside else "COMMIT")
    except BaseException:
        # SQLite may have undone it all already (a full disk, say), savepoints too.
        if conn.in_transaction:
            if inside:
                conn.execute(f"ROLLBACK TO {SAVEPOINT}")
                conn.execute(f"RELEASE {SAVEPOINT}")
            else:
                conn.execute("ROLLBACK")
        raise


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def exists(
    conn: sqlite3.Connection, table: str, where: str, params: Sequence[object] = ()
) -> bool:
    """Whether any row of `table` is as `where` says, found without loading any."""
    query = f"SELECT EXISTS (SELECT 1 FROM {table} WHERE {where})"
    return conn.execute(query, params).fetchone()[0] == 1


def how_many(
    conn: sqlite3.Connection, table: str, where: str, params: Sequence[object] = ()
) -> int:
    """How many rows of `table` are as `where` says."""
    return conn.execute(
        f"SELECT COUNT(*) FROM {table} WHERE {where}", params
    ).fetchone()[0]


def random_offset(
    conn: sqlite3.Connection,
    rng: random.Random,
    table: str,
    where: str,
    params: Sequence[object] = (),
    skip: int = 0,
) -> int | None:
    """Where one row of `table` as `where` says lies, at random past its first
    `skip`, as an OFFSET to read it by; None if there is none past them."""
    count = how_many(conn, table, where, params) - skip
    return skip + rng.randrange(count) if count > 0 else None


def db_time(moment: datetime) -> str:
    """A moment as stored: UTC, ISO 8601, to the second, so times sort as text."""
    if moment.tzinfo is None:
        raise ValueError("only aware datetimes can be stored")
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def parse_db_time(text: str) -> datetime:
    return datetime.fromisoformat(text)


def parse_db_time_or_none(text: str | None) -> datetime | None:
    """A stored time that may be missing (NULL, such as a letter not yet read)."""
    return parse_db_time(text) if text else None


def times_by_key(rows: Iterable[sqlite3.Row]) -> dict[str, list[datetime]]:
    """Rows of `key` and `at`, as each key's times, in the rows' order."""
    times: dict[str, list[datetime]] = {}
    for row in rows:
        times.setdefault(row["key"], []).append(parse_db_time(row["at"]))
    return times


def db_day(day: date) -> str:
    """A day as stored: ISO 8601, so days sort as text."""
    return day.isoformat()


def parse_db_day(text: str) -> date:
    return date.fromisoformat(text)


# How a column is read into a field of each type (see from_row). A field of any
# other type is read as stored if it is a plain value (see _plain), and otherwise
# must be given.
_READERS: dict[object, Callable[[Any], object]] = {
    datetime: parse_db_time,
    datetime | None: parse_db_time_or_none,
    date: parse_db_day,
    bool: bool,
    tuple[str, ...]: lambda text: tuple(json.loads(text)),
}


def from_row[T](cls: type[T], row: sqlite3.Row, **given: object) -> T:
    """The dataclass `cls` from `row`: each field read from the column of its name
    by its type (see _READERS), but for those `given`. Raises TypeError for a field
    of another type that is not given."""
    values: dict[str, object] = {}
    for name, read in _readers(cls):
        if name in given:
            values[name] = given[name]
        elif read is None:
            raise TypeError(f"{cls.__name__}.{name} is not read as stored: give it")
        else:
            values[name] = read(row[name])
    return cls(**values)


def columns(
    cls: type,
    *,
    of: str = "",
    leave_out: Collection[str] = (),
    renamed: Mapping[str, str] | None = None,
) -> str:
    """The columns a SELECT reads `cls` from (see from_row): a column for each field,
    but for those in `leave_out`, which are not columns, and those `renamed`, read
    from another column under the field's name; of the table `of`, if given."""
    renamed = renamed or {}
    table = f"{of}." if of else ""
    return ", ".join(
        f"{table}{renamed[name]} AS {name}" if name in renamed else f"{table}{name}"
        for name, _ in _readers(cls)
        if name not in leave_out
    )


def insert[T](
    conn: sqlite3.Connection, table: str, cls: type[T], values: Mapping[str, object]
) -> T:
    """A new row in `table` from its columns' `values`, read back as stored into the
    dataclass `cls`."""
    row = conn.execute(
        f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks(len(values))}) "
        f"RETURNING {columns(cls)}",
        tuple(values.values()),
    ).fetchone()
    return from_row(cls, row)


@functools.cache
def _readers(cls: type) -> tuple[tuple[str, Callable[[Any], object] | None], ...]:
    """A dataclass's fields, each with how its column is read, or None if it is not
    read as stored."""
    hints = typing.get_type_hints(cls)
    return tuple(
        (field.name, _reader(hints[field.name]))
        for field in dataclasses.fields(cls)
        if field.init
    )


def _reader(hint: object) -> Callable[[Any], object] | None:
    hint = _unaliased(hint)
    if hint in _READERS:
        return _READERS[hint]
    return _as_stored if _plain(hint) else None


def _plain(hint: object) -> bool:
    """Whether a field of type `hint` is stored as it is: a number, text, a Literal
    kind, or one of those or None."""
    hint = _unaliased(hint)
    origin = typing.get_origin(hint)
    if origin is typing.Literal:
        return True
    if origin is types.UnionType:
        return all(_plain(arg) for arg in typing.get_args(hint))
    return hint in (int, float, str, types.NoneType)


def _unaliased(hint: object) -> object:
    """`hint`, through any type aliases (`type Kind = Literal[...]`)."""
    while isinstance(hint, typing.TypeAliasType):
        hint = hint.__value__
    return hint


def _as_stored(value: object) -> object:
    return value


def marks(count: int) -> str:
    """The places for `count` values in a query's IN list: "?, ?, ?"."""
    return ", ".join("?" * count)


# The most values a query's IN list is given at once (see in_parts).
IN_PART = 500


def in_parts[T](values: Sequence[T]) -> Iterator[list[T]]:
    """`values` in parts of at most IN_PART, each without repeats."""
    for start in range(0, len(values), IN_PART):
        yield list(dict.fromkeys(values[start : start + IN_PART]))


def save_state(conn: sqlite3.Connection, name: str, value: Any, at: datetime) -> None:
    """Save a named piece of the resident's state as JSON, in a transaction of its
    own (wrap related ones in another)."""
    with transaction(conn):
        conn.execute(
            """
            INSERT INTO state (name, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT (name) DO UPDATE
            SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (name, json.dumps(value), db_time(at)),
        )


def load_state_value(conn: sqlite3.Connection, name: str) -> Any | None:
    """One named piece of the resident's state, or None if it was never saved."""
    row = conn.execute("SELECT value FROM state WHERE name = ?", (name,)).fetchone()
    return json.loads(row[0]) if row is not None else None


def copy_database(conn: sqlite3.Connection, to: Path) -> None:
    """Copy the database whole with SQLite's backup, safe while it is written to;
    notes still waiting to be checked are left out, as one may yet be discarded."""
    with closing(sqlite3.connect(to, autocommit=True)) as copy:
        conn.backup(copy)
        copy.execute("PRAGMA secure_delete = ON")
        copy.execute("DELETE FROM letters WHERE screening = 'waiting'")


def _migrate(conn: sqlite3.Connection, backups: Path | None = None) -> None:
    current = schema_version(conn)
    if current > SCHEMA_VERSION:
        raise StorageError(
            f"The database is at schema version {current}, but this version of hearth "
            f"only knows up to {SCHEMA_VERSION}. Update hearth before opening it."
        )
    if backups is not None and 0 < current < SCHEMA_VERSION:
        _keep_before_upgrade(conn, backups, current)
    if 0 < current < SCHEMA_VERSION:
        drop_made_triggers(conn)
    # Rebuilding a table others refer to needs foreign keys off, which switch only
    # outside a transaction; so each version is checked for dangling rows instead.
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        for version in range(current + 1, SCHEMA_VERSION + 1):
            _upgrade_to(conn, version)
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def drop_made_triggers(conn: sqlite3.Connection) -> None:
    """Drop every trigger hearth made at a start (see MADE_TRIGGERS)."""
    made = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'trigger' AND name GLOB ?",
        (f"{MADE_TRIGGERS}*",),
    ).fetchall()
    with transaction(conn):
        for (name,) in made:
            conn.execute(f'DROP TRIGGER "{name}"')


def _upgrade_to(conn: sqlite3.Connection, version: int) -> None:
    """Bring the database up to `version`, whole or not at all; StorageError if it
    cannot, or would leave a row referring to none."""
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.executescript(MIGRATIONS[version - 1])
        referring_to_none = conn.execute("PRAGMA foreign_key_check").fetchall()
        if not referring_to_none:
            conn.execute(f"PRAGMA user_version = {version}")
            conn.execute("COMMIT")
            return
        conn.execute("ROLLBACK")
    except sqlite3.Error as error:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise StorageError(
            f"Could not update the database to schema version {version}: {error}"
        ) from error
    tables = sorted({row[0] for row in referring_to_none})
    raise StorageError(
        f"Could not update the database to schema version {version}: it would leave "
        f"rows in {', '.join(tables)} referring to rows that are not there."
    )


def _keep_before_upgrade(conn: sqlite3.Connection, backups: Path, version: int) -> None:
    """Keep a copy of the database at `version` in `backups`, never deleted; no
    upgrade goes ahead without one."""
    day = datetime.now(UTC).astimezone().date().isoformat()
    kept = backups / f"version-{version}-before-upgrade-{day}.sqlite3"
    try:
        backups.mkdir(parents=True, exist_ok=True)
        copy_database(conn, kept)
    except (OSError, sqlite3.Error) as error:
        raise StorageError(
            f"Could not keep a copy of the database before upgrading it: {error}"
        ) from error
