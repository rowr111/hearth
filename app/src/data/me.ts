// Who is logged in on this device, for the top right corner of every page: at home,
// hearth says (see its api.frame.me); at the front door, the door does (see its
// signing_in.php), with the words to log out and to read how logging in works, the
// latter with no one logged in too, so a page knows that page is there (the About
// page points friends to it).

// Where it is said.
export const ME_DATA = "/api/me";

// Who is logged in, by name, or no one; and, at the front door, the words for
// logging out (with someone logged in), and for the page on how logging in works.
export type Me = {
  name: string | null;
  logOut?: string;
  how?: string;
};

// Where the front door logs a device out, and tells how logging in works.
export const LOG_OUT = "/logout";
export const HOW_LOGGING_IN_WORKS = "/logging-in";
