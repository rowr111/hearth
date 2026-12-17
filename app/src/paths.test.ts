import { expect, it, vi } from "vitest";
import { DETAILS, isAppPage, searchOf, withParam } from "./paths";

it("knows the app's pages whatever follows their path, and no others", () => {
  expect(isAppPage(DETAILS)).toBe(true);
  expect(isAppPage(`${DETAILS}#feed`)).toBe(true);
  expect(isAppPage("/note?about=3")).toBe(true);
  expect(isAppPage("/language?to=ja")).toBe(false);
  expect(isAppPage("/detailsx")).toBe(false);
});

it("sets one thing in a query, or takes it out, leaving the rest", () => {
  const search = new URLSearchParams("q=moss&revoke=b");
  expect(withParam(search, "q", "fern").toString()).toBe("q=fern&revoke=b");
  expect(withParam(search, "q", "").toString()).toBe("revoke=b");
  expect(withParam(search, "month", null).toString()).toBe("q=moss&revoke=b");
  expect(withParam(search, "month", "2026-11").toString()).toBe(
    "q=moss&revoke=b&month=2026-11",
  );
  // The query it was given stays as it was.
  expect(search.toString()).toBe("q=moss&revoke=b");
});

it("gives a query as an address's search, also where URLSearchParams has no size", () => {
  expect(searchOf(new URLSearchParams("month=2026-11"))).toBe("?month=2026-11");
  expect(searchOf(new URLSearchParams())).toBe("");
  // As on Safari 16, the build's oldest.
  vi.spyOn(URLSearchParams.prototype, "size", "get").mockReturnValue(
    undefined as unknown as number,
  );
  expect(searchOf(new URLSearchParams("month=2026-11"))).toBe("?month=2026-11");
});
