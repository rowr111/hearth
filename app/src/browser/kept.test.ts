import { expect, it, vi } from "vitest";
import { keep, keepForTab, keepList, kept, keptForTab, keptList } from "./kept";

it("keeps text by its name, in place of what was kept by it before", () => {
  expect(kept("hearth test")).toBeNull();
  keep("hearth test", "one");
  keep("hearth test", "two");
  expect(kept("hearth test")).toBe("two");
  expect(window.localStorage.getItem("hearth test")).toBe("two");
});

it("in a browser that keeps nothing, has nothing kept, and never fails", () => {
  const refused = () => {
    throw new DOMException("Storage is off.", "SecurityError");
  };
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(refused);
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(refused);
  expect(() => keep("hearth test", "one")).not.toThrow();
  expect(kept("hearth test")).toBeNull();
  expect(() => keepForTab("hearth test", "one")).not.toThrow();
  expect(keptForTab("hearth test")).toBeNull();
});

it("keeps text for this tab alone apart from what is kept for good", () => {
  keepForTab("hearth test", "for now");
  expect(keptForTab("hearth test")).toBe("for now");
  expect(window.sessionStorage.getItem("hearth test")).toBe("for now");
  expect(kept("hearth test")).toBeNull();
});

it("keeps a list as JSON, and takes anything else kept as an empty one", () => {
  expect(keptList("hearth test")).toEqual([]);
  keepList("hearth test", [3, "four"]);
  expect(keptList("hearth test")).toEqual([3, "four"]);
  keep("hearth test", "{}");
  expect(keptList("hearth test")).toEqual([]);
  keep("hearth test", "not JSON");
  expect(keptList("hearth test")).toEqual([]);
});
