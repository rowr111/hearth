import { act, fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { Popup } from "./Popup";

// A popup open on a poem, at the poem's `top`, telling `onClose`.
function poem(onClose: () => void, top: unknown = 1) {
  return (
    <Popup open onClose={onClose} label="A poem" close="Close" top={top}>
      <p>Moss on the stones</p>
    </Popup>
  );
}

function dialog() {
  return document.querySelector("dialog") as HTMLDialogElement;
}

// A popup on a list of poems, or one of them, open (`reading`), with a way back.
function poems(reading: string | null) {
  return (
    <Popup
      open
      onClose={() => {}}
      label="Poems"
      close="Close"
      back={reading ? { label: "Back", onClick: () => {} } : null}
      top={reading ?? "list"}
    >
      {reading ? (
        <h2>{reading}</h2>
      ) : (
        <ul>
          <li>
            <button type="button">Moss</button>
          </li>
          <li>
            <button type="button">Fern</button>
          </li>
        </ul>
      )}
    </Popup>
  );
}

it("is named for what it shows", () => {
  render(poems(null));
  expect(screen.getByRole("dialog", { name: "Poems" })).toBe(dialog());
});

it("gives the focus lost with what it showed to the new heading, and back on returning", () => {
  const { rerender } = render(poems(null));
  screen.getByRole("button", { name: "Fern" }).focus();
  rerender(poems("Fern"));
  expect(document.activeElement).toBe(screen.getByRole("heading"));
  screen.getByRole("button", { name: "Back" }).focus();
  rerender(poems(null));
  expect(document.activeElement).toBe(
    screen.getByRole("button", { name: "Fern" }),
  );
});

it("leaves the focus where it is when it is not lost", () => {
  const { rerender } = render(poems(null));
  const close = screen.getByRole("button", { name: "Close" });
  close.focus();
  rerender(poems("Fern"));
  expect(document.activeElement).toBe(close);
});

it("closes on a click outside it, not on one inside it", () => {
  const onClose = vi.fn();
  render(poem(onClose));
  fireEvent.click(screen.getByText("Moss on the stones"));
  expect(onClose).not.toHaveBeenCalled();
  // Outside it is the dialog itself, round its inside.
  fireEvent.pointerDown(dialog());
  fireEvent.click(dialog());
  expect(onClose).toHaveBeenCalledOnce();
});

it("stays open when a press inside it ends outside it, as in selecting text", () => {
  const onClose = vi.fn();
  render(poem(onClose));
  // The browser sends the click to the dialog, where the press and the letting go
  // meet.
  fireEvent.pointerDown(screen.getByText("Moss on the stones"));
  fireEvent.click(dialog());
  expect(onClose).not.toHaveBeenCalled();
});

it("tells onClose when the browser closes it, as on Escape", () => {
  const onClose = vi.fn();
  render(poem(onClose));
  act(() => dialog().close());
  expect(onClose).toHaveBeenCalledOnce();
});

it("closes as it is taken off the page while open, so the focus goes back", () => {
  const { unmount } = render(poem(() => {}));
  const closing = vi.spyOn(dialog(), "close");
  unmount();
  expect(closing).toHaveBeenCalledOnce();
});

it("goes back to its start when what it shows changes", () => {
  const onClose = vi.fn();
  const { rerender } = render(poem(onClose));
  dialog().scrollTop = 120;
  rerender(poem(onClose));
  expect(dialog().scrollTop).toBe(120);
  rerender(poem(onClose, 2));
  expect(dialog().scrollTop).toBe(0);
});

it("goes back to where the reader was in what it showed before", () => {
  const onClose = vi.fn();
  // A list read part way down, as the reader scrolls it.
  const { rerender } = render(poem(onClose, "list"));
  dialog().scrollTop = 300;
  fireEvent.scroll(dialog());
  // One of its paintings, then back to the list.
  rerender(poem(onClose, "painting"));
  expect(dialog().scrollTop).toBe(0);
  rerender(poem(onClose, "list"));
  expect(dialog().scrollTop).toBe(300);
});
