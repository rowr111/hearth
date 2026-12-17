// Loading the page again from hearth, as the browser's reload button does: in one
// place, so tests can stand in for it (the test browser cannot load pages).

export function reloadPage() {
  window.location.reload();
}
