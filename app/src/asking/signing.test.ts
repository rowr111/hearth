import { expect, it } from "vitest";
import {
  codeKey,
  deviceKeys,
  publicKey,
  signature,
  signedText,
  typedCode,
} from "./signing";

// The same example as hearth's own test (tests/frontdoor/test_devices.py): a note
// with Japanese in it, its fields not in the order they are signed in.
const HELLO = String.fromCodePoint(0x3053, 0x3093, 0x306b, 0x3061, 0x306f);
const FIELDS = { note: `Hello, Juniper! ${HELLO}`, from: "keeper", about: "" };
const AT = 1764590400000;
const NONCE = "AAECAwQFBgcICQoLDA0ODw";
// And its signature by device 1, with the key of the device hearth's tests pair
// (tests/front_door.py), with that key's public half.
const DEVICE_SIGNATURE =
  "d2jnQaWdzoUSpzA44T09kOOw10yRjRlQU-0QbqvLpfmNLQkERo6_P2w-0NnmxY3YGT4DUTwolz9AFRYXxc0pRw";
const DEVICE_PUBLIC_KEY =
  "BEJ_vLDSxurGuVnKI_P4DlJhRn3avT7-rChW1BkBzGXxxXR_f0QNuWo3cQ52bCMAwlSU3K6v_UMjr7hTu3aUvxc";

// A device's key, and how it signs, as signing.ts has them.
const DEVICE_KEY = { name: "ECDSA", namedCurve: "P-256" };
const DEVICE_SIGNING = { name: "ECDSA", hash: "SHA-256" };

// Whether `signed`, a device's signature in base64url, is `text`'s, by the device
// whose public key is `key`, as a browser checks it.
async function checks(
  key: string,
  text: Uint8Array<ArrayBuffer>,
  signed: string,
): Promise<boolean> {
  const imported = await crypto.subtle.importKey(
    "raw",
    unbase64url(key),
    DEVICE_KEY,
    false,
    ["verify"],
  );
  return crypto.subtle.verify(
    DEVICE_SIGNING,
    imported,
    unbase64url(signed),
    text,
  );
}

// The bytes `text` is in base64url, with no padding.
function unbase64url(text: string): Uint8Array<ArrayBuffer> {
  const binary = atob(text.replaceAll("-", "+").replaceAll("_", "/"));
  return Uint8Array.from(binary, (character) => character.charCodeAt(0));
}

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

it("checks the example's signature by a device's key as hearth does", async () => {
  const text = signedText("/api/note", "1", AT, NONCE, FIELDS);
  expect(await checks(DEVICE_PUBLIC_KEY, text, DEVICE_SIGNATURE)).toBe(true);
  const other = signedText("/api/note", "2", AT, NONCE, FIELDS);
  expect(await checks(DEVICE_PUBLIC_KEY, other, DEVICE_SIGNATURE)).toBe(false);
});

it("signs with a key of the device's own, its private half never read back", async () => {
  const keys = await deviceKeys();
  const signed = await signature(keys.privateKey, "/api/note", "1", FIELDS);
  expect(signed).toMatch(/^1\.\d{13}\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{86}$/);
  const [, at, nonce = "", signedBy = ""] = signed.split(".");
  const text = signedText("/api/note", "1", Number(at), nonce, FIELDS);
  // Its public half as hearth reads it: the point, uncompressed (0x04 first).
  const shown = await publicKey(keys);
  expect(shown).toMatch(/^B[A-Za-z0-9_-]{86}$/);
  expect(await checks(shown, text, signedBy)).toBe(true);
  expect(keys.privateKey.extractable).toBe(false);
  await expect(
    crypto.subtle.exportKey("pkcs8", keys.privateKey),
  ).rejects.toThrow();
});
