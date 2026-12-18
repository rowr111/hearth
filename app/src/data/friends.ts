// The Friends page's data (see hearth's api.friends).

import type { FormsData, Listed, PageLink, Part } from "./shared";

// A friend with an invite: their name, when they came and their notes, how well the
// resident knows them, once they have been in touch, and the way to revoke it.
export type Friend = {
  id: string;
  name: string;
  about: Part[];
  friendship: string | null;
  revoke: PageLink;
};

// The Friends page, the owner's alone: what its forms are sent with; the question
// whether to revoke an invite, when the address asks it; everyone with an invite
// whose name has the search in it (`showing` says so while it searches); the
// friends whose invites are revoked, if any; and at the front door alone, the
// invite form, which also makes a friend a new link (`invite`), and the form to
// pair the owner's device, with what is said of each paired device by its id,
// which only that device knows (`device`).
export type FriendsPage = FormsData & {
  updated: string;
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
