// Moving the keyboard's focus: to what a script names, or back into a popup.

// What can take the keyboard's focus, in order.
const CONTROLS = "a[href], button, input, select, textarea, summary";

// Focus `element` without scrolling; one that is no control (a heading) takes it
// from a script alone (tabindex -1), never from the Tab key.
export function takeFocus(element: HTMLElement) {
  if (!element.matches(CONTROLS) && !element.hasAttribute("tabindex")) {
    element.tabIndex = -1;
  }
  element.focus({ preventScroll: true });
}

// The controls in `element`, in order.
export function controlsIn(element: HTMLElement): HTMLElement[] {
  return [...element.querySelectorAll<HTMLElement>(CONTROLS)];
}

// Whether the focus is lost from what a popup shows: gone with what had it, on the
// dialog itself, or on a control just disabled.
export function focusLost(dialog: HTMLElement): boolean {
  const active = document.activeElement;
  return (
    active === null ||
    active === dialog ||
    !dialog.contains(active) ||
    active.matches(":disabled")
  );
}

// Focus `element` in a popup if the focus is lost there, as a piece's heading does
// once its text comes.
export function focusIfLost(element: HTMLElement | null) {
  const shown = element?.closest("dialog");
  if (element && shown && focusLost(shown)) {
    takeFocus(element);
  }
}
