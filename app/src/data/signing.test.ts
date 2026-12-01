import { expect, it } from "vitest";
import { codeKey, signature, signedText, typedCode } from "./signing";

// The same example as hearth's own test (tests/frontdoor/test_devices.py): a note
// with Japanese in it, its fields not in the order they are signed in.
const HELLO = String.fromCodePoint(0x3053, 0x3093, 0x306b, 0x3061, 0x306f);
const FIELDS = { note: `Hello, Juniper! ${HELLO}`, from: "keeper", about: "" };
const AT = 1764590400000;
const NONCE = "AAECAwQFBgcICQoLDA0ODw";

it("signs a form as hearth checks it", async () => {
  const key = await codeKey("MZXW6YTBOI2DMNBVGQ3TQOJQG");
  expect(await signature(key, "/api/note", "3", FIELDS, AT, NONCE)).toBe(
    `3.${AT}.${NONCE}.kx0Y3aJuETVq_ApuBewDNmBVGeS8GYoqMiHojdvE8_I`,
  );
});

it("writes each field by its length in UTF-8, in the order of their names", () => {
  const text = new TextDecoder().decode(
    signedText("/api/note", "3", AT, NONCE, FIELDS),
  );
  expect(text).toBe(
    `hearth owner form\n/api/note\n3\n${AT}\n${NONCE}\n` +
      `5:about0:4:from6:keeper4:note31:Hello, Juniper! ${HELLO}`,
  );
});

it("takes a code however it is typed", async () => {
  expect(typedCode(" mzxw6-ytb0i-2dmnb-vgq3t-qojqg ")).toBe(
    "MZXW6YTBOI2DMNBVGQ3TQOJQG",
  );
  expect(typedCode("1 8")).toBe("IB");
  const typed = await codeKey("mzxw6-ytboi-2dmnb-vgq3t-qojqg");
  expect(await signature(typed, "/api/note", "3", FIELDS, AT, NONCE)).toContain(
    "kx0Y3aJuETVq_ApuBewDNmBVGeS8GYoqMiHojdvE8_I",
  );
});

it("makes a one-time number of its own for each form", async () => {
  const key = await codeKey("MZXW6YTBOI2DMNBVGQ3TQOJQG");
  const one = await signature(key, "/api/note", "3", FIELDS);
  const two = await signature(key, "/api/note", "3", FIELDS);
  expect(one).toMatch(/^3\.\d{13}\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}$/);
  expect(one.split(".")[2]).not.toBe(two.split(".")[2]);
});
