import { fireEvent, screen } from "@testing-library/react";
import { expect, it, onTestFinished, vi } from "vitest";
import { ANSWER_WAIT_MS, LATER_EVERY_MS } from "../asking/fetching";
import type { GiftForm } from "../data/town";
import {
  fakeHearth,
  inApp,
  type Posted,
  STILL_QUEUED,
  sent,
  WAITING,
  wait,
} from "../testing/testing";
import { giftForm } from "../testing/town";
import { LeaveGift } from "./Gifts";

const FORM = giftForm();

const LEFT =
  "You left a brass bell in the willow's hollow for Juniper to find.";

function dialog() {
  return document.querySelector("dialog");
}

// Its link, clicked: the popup with the form opens.
function opened(form: GiftForm = FORM) {
  inApp(<LeaveGift form={form} />);
  expect(dialog()?.hasAttribute("open")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: form.heading }));
  expect(dialog()?.hasAttribute("open")).toBe(true);
}

it("is a link that opens the form in a popup, as the page's address says", () => {
  const router = inApp(<LeaveGift form={FORM} />);
  const link = screen.getByRole("button", { name: "Leave a gift for Juniper" });
  expect(link.className).toBe("gift-link");
  fireEvent.click(link);
  expect(dialog()?.hasAttribute("open")).toBe(true);
  expect(router.state.location.search).toBe("?gift=1");
  // The page is not scrolled to its top.
  expect(router.state.preventScrollReset).toBe(true);
  expect(
    screen.getByRole("heading", { name: "Leave a gift for Juniper" }).tagName,
  ).toBe("H2");
  expect(screen.getByText("Something to mend").tagName).toBe("LEGEND");
  expect(
    screen.getByLabelText("a wind-up frog: its key will not turn"),
  ).toBeTruthy();
  expect(
    screen.getByText(
      "Juniper will know it is from you, as will anyone watching.",
    ).className,
  ).toBe("status");
});

it("is open while the page's address says so, which closing it takes away", () => {
  const router = inApp(<LeaveGift form={FORM} />, "/?gift=1");
  expect(dialog()?.hasAttribute("open")).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(dialog()?.hasAttribute("open")).toBe(false);
  expect(router.state.location.search).toBe("");
  expect(router.state.preventScrollReset).toBe(true);
});

it("leaves the gift chosen, anonymously if asked, and says so in the form's place", async () => {
  const asked = fakeHearth(() => undefined, {
    status: 200,
    body: { said: LEFT },
  });
  opened();
  fireEvent.click(screen.getByLabelText("a brass bell"));
  fireEvent.click(screen.getByLabelText("Leave it anonymously"));
  // Said in the form's status region, there before, so a screen reader reads it.
  const region = document.querySelector('.gifts [role="status"]');
  expect(region?.textContent).toBe("");
  fireEvent.click(screen.getByText("Leave it in the hollow"));
  const said = await screen.findByText(LEFT);
  expect(said.className).toBe("sent");
  expect(region?.contains(said)).toBe(true);
  expect(sent(asked)).toEqual([
    ["/api/gift", { token: "the-token", offering: "2", anonymous: "1" }],
  ]);
  expect(document.querySelector("form")).toBeNull();
  // Nothing more to do but close it: no button to leave another.
  const buttons = screen.getAllByRole("button", { hidden: true });
  expect(buttons.map((button) => button.textContent)).toEqual([
    "Leave a gift for Juniper",
    "Close",
  ]);
});

it("says a gift waiting for hearth is left, and what hearth says once it answers", async () => {
  let answer: Posted | undefined;
  fakeHearth(
    () => undefined,
    STILL_QUEUED,
    () => answer,
  );
  vi.useFakeTimers();
  onTestFinished(() => {
    vi.useRealTimers();
  });
  opened();
  fireEvent.click(screen.getByLabelText("a brass bell"));
  fireEvent.click(screen.getByText("Leave it in the hollow"));
  await wait(ANSWER_WAIT_MS + 1000);
  expect(screen.getByText(WAITING).className).toBe("sent");
  expect(document.querySelector("form")).toBeNull();
  answer = { status: 200, body: { said: LEFT } };
  await wait(LATER_EVERY_MS);
  expect(screen.getByText(LEFT)).toBeTruthy();
  expect(screen.queryByText(WAITING)).toBeNull();
});

it("opens at the form each time, not at what was said before", async () => {
  fakeHearth(() => undefined, { status: 200, body: { said: LEFT } });
  opened();
  fireEvent.click(screen.getByLabelText("a brass bell"));
  fireEvent.click(screen.getByText("Leave it in the hollow"));
  await screen.findByText(LEFT);
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(dialog()?.hasAttribute("open")).toBe(false);
  fireEvent.click(
    screen.getByRole("button", { name: "Leave a gift for Juniper" }),
  );
  expect(screen.queryByText(LEFT)).toBeNull();
  expect(document.querySelector("form")).not.toBeNull();
});

it("says why a gift could not be left, keeping what was chosen", async () => {
  const asked = fakeHearth(() => undefined, {
    status: 409,
    body: {
      refused: ["That gift is no longer on offer; there are new ones today."],
    },
  });
  opened();
  fireEvent.click(screen.getByLabelText("a honey cake"));
  fireEvent.click(screen.getByText("Leave it in the hollow"));
  const why = await screen.findByText(/no longer on offer/);
  expect(why.closest("p")?.className).toBe("refused");
  expect(sent(asked)).toEqual([
    ["/api/gift", { token: "the-token", offering: "1" }],
  ]);
  const cake = screen.getByLabelText("a honey cake") as HTMLInputElement;
  expect(cake.checked).toBe(true);
});

it("says when there are no gifts to leave", () => {
  opened({ ...FORM, kinds: [] });
  expect(
    screen.getByText("There are no gifts to leave just now.").tagName,
  ).toBe("P");
  expect(document.querySelector("form")).toBeNull();
});

// The form with the gifts whose ids are given marked left already.
function withLeft(...ids: number[]): GiftForm {
  return {
    ...FORM,
    kinds: FORM.kinds.map((kind) => ({
      ...kind,
      gifts: kind.gifts.map((gift) => ({
        ...gift,
        left: ids.includes(gift.id),
      })),
    })),
  };
}

it("greys out a gift left already today, which cannot be chosen again", () => {
  opened(withLeft(2));
  const bell = screen.getByRole("radio", { name: /a brass bell/ });
  expect((bell as HTMLInputElement).disabled).toBe(true);
  expect(bell.closest("label")?.textContent?.trim()).toBe(
    "a brass bell left today",
  );
  expect(screen.getByText("left today").className).toBe("status");
  const cake = screen.getByLabelText("a honey cake") as HTMLInputElement;
  expect(cake.disabled).toBe(false);
  const button = screen.getByText(
    "Leave it in the hollow",
  ) as HTMLButtonElement;
  expect(button.disabled).toBe(false);
});

it("has nothing to leave once every gift was left today", () => {
  opened(withLeft(1, 2, 3));
  expect(screen.getAllByText("left today")).toHaveLength(3);
  const button = screen.getByText(
    "Leave it in the hollow",
  ) as HTMLButtonElement;
  expect(button.disabled).toBe(true);
});

it("says so in the form's place once a friend has left as many as they may", () => {
  const spent =
    "You have left as many gifts as a friend can for now. You can leave another a day after you left the first of these.";
  opened({ ...withLeft(1, 2), spent });
  expect(screen.getByText(spent).tagName).toBe("P");
  expect(screen.getByText(spent).className).toBe("status");
  expect(document.querySelector("form")).toBeNull();
});
