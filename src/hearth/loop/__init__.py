"""The loop: keeps the world, needs and memory moving, and asks the mind to choose.

Every tick it catches the world up, moves the needs along, and records what happened in
the feed and memory. When the resident has nothing under way, it asks the mind for its
next moves. The resident's state is saved as it changes, so a restart carries on where
it left off, catching up on the time the program was stopped.

The loop itself (see core) holds the resident's life, which all its parts share (see
life), and the parts, each with what it does: translating what the pages show
(translating), the weather, happenings and chores (outdoors), finds (finds), mail and
the noticeboard (mail), reading and looking things up (reading), writing at the desk
(desk), painting at the easel (easel), making up tunes at the keyboard (keyboard), its
crafts (crafts), and the night's look back (night).
"""

from hearth.loop.core import Loop

__all__ = ["Loop"]
