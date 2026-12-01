"""hearth's data for the app (see web): what every page has around it, the frame,
and each page the app shows, as values ready to send as JSON, a module for each.

Each is made with what every page needs (see context), reading the database
read-only, in the language a request is answered in, and for the view it is
answered in: the public view (see PageContext.visitor) leaves out what is the
owner's alone. Everything is plain text, already worded, never HTML: the app
escapes all it shows. Times come written out as the pages write them
(see when), with the moments themselves for machines. What the resident or the
owner wrote comes as text, marked English where a page in another language shows it
as it was written (see Translated). A sentence with a time in it comes in parts
(see Words.parts), as does one with a link, or with something the resident wrote.
What every page is made with is in shared.

- frame: the language, the title, the resident's name, the menu and the language
  picker.
- details, Details: what it is told (the owner's alone, since it would help anyone
  writing a note to steer it); its latest thoughts and what it is holding; the feed.
- who_it_is, Who it is: what is on its mind; the notes it left itself for
  tomorrow; its character sheet, the owner's lines beside its own; how its lines and
  beliefs have changed; what it has decided; what it has said about itself; what it
  thinks, and used to think; what it is into; its practice, with its latest note on
  each craft and any ask to learn a new one; what today has cost (the owner's
  alone).
- days, Its days: last night's look back, the days before in brief, today's diary
  and today's thoughts (only when asked for, since there can be a few hundred), what
  it found and kept, the threads it closed, and the noticeboard.
- memories, Memories: what it keeps for good, and what it remembers most just now,
  each with how strong it is in a word ("vivid"), and for the owner as a number too.
- town and town_state, the Town page: its panels and cards, and the town's state,
  from which the app draws the town.
- note, the note page (the owner's alone): the ask to learn a craft, the form to
  leave a note, the letters between the resident and everyone, and the question
  whether to take one down; and what its forms do (see web's APP_ACTIONS), which
  answers with what to say, or why it will not (see shared's Refused).
- friends, Friends (the owner's alone): the notes held for the owner, everyone with
  an invite, with a search by name, the question whether to revoke an invite, and
  the invites revoked; and what its forms do, as the note page's.
- letters, Letters: every letter everyone may see.

Each module's page is its function of the same name (details.details), imported
from the module itself: the package does not gather them, as a function named like
its module would hide the module. The Town page's are named for what they are
(town.panels, town.cards).
"""
