// What this browser keeps for the pages, on this device alone, and never sent
// anywhere: which things pinned on the noticeboard it has seen (see town/pins),
// whether the sound is on, and how loud (sound/ear), and the town's hints: which
// things were clicked while they showed, and whether it has seen them (town/hints).
// Each is kept as text, or a list as JSON, by its name. A browser that keeps
// nothing (one set so, or some private windows) has nothing kept, and what was to
// be kept then lasts only until the page is left.

// What is kept by `name`, or null if nothing is.
export function kept(name: string): string | null {
  try {
    return window.localStorage.getItem(name);
  } catch {
    return null; // a browser that keeps nothing
  }
}

// Keep `value` by `name`, in place of what was kept by it before.
export function keep(name: string, value: string) {
  try {
    window.localStorage.setItem(name, value);
  } catch {
    // a browser that keeps nothing
  }
}

// The list kept by `name` (as JSON), or an empty one if nothing is, or nothing
// that can be read as one (a browser that keeps nothing has nothing kept).
export function keptList(name: string): unknown[] {
  try {
    const list: unknown = JSON.parse(kept(name) ?? "[]");
    return Array.isArray(list) ? list : [];
  } catch {
    return []; // something unreadable kept
  }
}

// Keep `list` by `name`, as JSON.
export function keepList(name: string, list: readonly unknown[]) {
  keep(name, JSON.stringify(list));
}
