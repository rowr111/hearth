// The pages the app shows itself: every one of hearth's. Any other address (the
// language picker's, say) is hearth's own, and a link to it loads as a page.
export const TOWN = "/";
export const DETAILS = "/details";
export const WHO_IT_IS = "/self";
export const DAYS = "/days";
export const MEMORIES = "/memories";
export const NOTE = "/note";
export const FRIENDS = "/friends";
export const LETTERS = "/letters";
export const ABOUT = "/about";
export const APP_PAGES: ReadonlySet<string> = new Set([
  TOWN,
  DETAILS,
  WHO_IT_IS,
  DAYS,
  MEMORIES,
  NOTE,
  FRIENDS,
  LETTERS,
  ABOUT,
]);
// The owner's alone: at the front door, anyone else is answered "not found".
export const OWNER_PAGES: ReadonlySet<string> = new Set([NOTE, FRIENDS]);

// Whether `href` is one of the app's pages, whatever follows its path ("?about=3",
// "#feed").
export function isAppPage(href: string): boolean {
  return APP_PAGES.has(href.split(/[?#]/)[0] ?? "");
}

// A copy of the query `search` with `name` set to `value`, or taken out for none.
export function withParam(
  search: URLSearchParams,
  name: string,
  value: string | null,
): URLSearchParams {
  const next = new URLSearchParams(search);
  if (value) {
    next.set(name, value);
  } else {
    next.delete(name);
  }
  return next;
}

// The query `query` as an address's search: "?" and it, or nothing when empty.
// Tested as text: URLSearchParams.size is missing before Safari 17 and Chrome 113.
export function searchOf(query: URLSearchParams): string {
  const text = query.toString();
  return text ? `?${text}` : "";
}
