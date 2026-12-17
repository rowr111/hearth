// The Friends page's data (see hearth's api.friends).

import type { Listed, PageLink, Part } from "./shared";

// A friend with an invite: their name, when they came and their notes, how well the
// resident knows them, once they have been in touch, and the way to revoke it.
export type Friend = {
  id: string;
  name: string;
  about: Part[];
  friendship: string | null;
  revoke: PageLink;
};

// The Friends page, the owner's alone: the token its forms are sent with, whether
// they are signed on the device (`signs`, at the front door: see signing), and what
// a form says when hearth cannot be reached (`trouble`); the question whether to
// revoke an invite, when the address asks it; everyone with an invite whose name has
// the search in it, with the search and what it is showing (`showing`, while it
// searches); the friends whose invites are revoked, if any; and, at the front door
// alone, what the page needs to make an invite, and a new link for a friend, and to
// show the link once it is made (`invite`), and to pair the device the owner is on
// (`device`): what is said of each paired device, by its id, which only the device
// knows.
export type FriendsPage = {
  updated: string;
  token: string;
  signs: boolean;
  trouble: string;
  confirm: {
    person: string;
    heading: string;
    text: string;
    confirm: string;
    keep: string;
  } | null;
  friends: Listed<Friend> & {
    about: string;
    search: { label: string; button: string };
    showing: Part[] | null;
  };
  revoked: {
    heading: string;
    items: { id: string; name: string; about: Part[] }[];
  } | null;
  invite: {
    heading: string;
    about: string;
    label: string;
    // How long a username may be, at least and at most, as hearth takes it.
    least: number;
    max: number;
    button: string;
    newLink: string;
    newLinkOut: string;
    copy: string;
    copied: string;
  } | null;
  device: {
    heading: string;
    about: string;
    paired: Record<string, string>;
    unpaired: string;
    label: string;
    button: string;
    cannot: string;
  } | null;
};
