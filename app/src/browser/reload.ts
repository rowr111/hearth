// Loading the page again from hearth, as the browser's reload button does, or
// another of its pages: in one place, so tests can stand in for them (the test
// browser cannot load pages).

export function reloadPage() {
  window.location.reload();
}

export function loadPage(path: string) {
  window.location.assign(path);
}
