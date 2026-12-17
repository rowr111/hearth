"""hearth's data for the app (see routes): the frame around every page, and each page
the app shows, a module each, as values ready to send as JSON.

Each is made reading the database read-only, in the request's language, for whoever
is looking (see Viewer): anyone but the owner sees the public view, without what is
the owner's alone. Everything is plain text, already worded, never HTML: the app
escapes all it shows. Times come written out, with the moments for machines. What
the resident or the owner wrote comes marked English where a page in another
language shows it as written (see Translated); a sentence with a time, a link or
something the resident wrote comes in parts (see Words.parts).

Each module's page is its function of the same name (details.details; the Town
page's are town.panels and town.cards), imported from the module itself: a function
named like its module would hide the module.
"""
