import { beforeEach, expect, it, vi } from "vitest";
import {
  codeKey,
  deviceKeys,
  keepPairing,
  keptPairing,
  type Pairing,
  publicKey,
  SIGNED,
  signature,
  signedFields,
  signedText,
  typedCode,
} from "./signing";

// hearth's own test's example (tests/frontdoor/test_devices.py): a note with
// Japanese in it, its fields not in the order they are signed in.
const HELLO = String.fromCodePoint(0x3053, 0x3093, 0x306b, 0x3061, 0x306f);
const FIELDS = { note: `Hello, Juniper! ${HELLO}`, from: "keeper", about: "" };
const AT = 1764590400000;
const NONCE = "AAECAwQFBgcICQoLDA0ODw";
// Its signature by device 1, with the key hearth's tests pair (tests/front_door.py),
// and that key's public half.
const DEVICE_SIGNATURE =
  "d2jnQaWdzoUSpzA44T09kOOw10yRjRlQU-0QbqvLpfmNLQkERo6_P2w-0NnmxY3YGT4DUTwolz9AFRYXxc0pRw";
const DEVICE_PUBLIC_KEY =
  "BEJ_vLDSxurGuVnKI_P4DlJhRn3avT7-rChW1BkBzGXxxXR_f0QNuWo3cQ52bCMAwlSU3K6v_UMjr7hTu3aUvxc";

// A device's key, and how it signs, as signing.ts has them.
const DEVICE_KEY = { name: "ECDSA", namedCurve: "P-256" };
const DEVICE_SIGNING = { name: "ECDSA", hash: "SHA-256" };

// Whether `signed` (base64url) is `text`'s signature by the device whose public key
// is `key`.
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

// The bytes of unpadded base64url `text`.
function unbase64url(text: string): Uint8Array<ArrayBuffer> {
  const binary = atob(text.replaceAll("-", "+").replaceAll("_", "/"));
  return Uint8Array.from(binary, (character) => character.charCodeAt(0));
}

// The browser's database for pages (IndexedDB) stood in for, as jsdom has none: its
// stores kept in memory, each request answered a moment later, as a browser does.
function fakeIndexedDB() {
  const stores = new Map<string, Map<unknown, unknown>>();
  const later = (then: () => void) => setTimeout(then);
  const database = {
    createObjectStore: (name: string) => stores.set(name, new Map()),
    transaction(name: string) {
      const kept = stores.get(name) ?? new Map();
      const transaction = {
        oncomplete: () => {},
        objectStore: () => ({
          get: (key: unknown) => ({ result: kept.get(key) }),
          put(value: unknown, key: unknown) {
            kept.set(key, value);
            return { result: key };
          },
        }),
      };
      later(() => transaction.oncomplete());
      return transaction;
    },
    close: () => {},
  };
  return {
    open() {
      const opening = {
        result: database,
        onupgradeneeded: () => {},
        onsuccess: () => {},
      };
      later(() => {
        if (stores.size === 0) {
          opening.onupgradeneeded();
        }
        opening.onsuccess();
      });
      return opening;
    },
  };
}

beforeEach(() => {
  vi.stubGlobal("indexedDB", fakeIndexedDB());
});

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

it("keeps the device's pairing and gives it back", async () => {
  expect(await keptPairing()).toBeNull();
  const keys = await deviceKeys();
  await keepPairing({ device: "4", key: keys.privateKey });
  const kept = await keptPairing();
  expect(kept?.device).toBe("4");
  expect(kept?.key).toBe(keys.privateKey);
});

it("gives back nothing kept but a device and a key of its own", async () => {
  const code = await codeKey("MZXW6YTBOI2DMNBVGQ3TQOJQG");
  await keepPairing({ device: "4", key: code });
  expect(await keptPairing()).toBeNull();
  const keys = await deviceKeys();
  await keepPairing({ key: keys.privateKey } as unknown as Pairing);
  expect(await keptPairing()).toBeNull();
});

it("sends a form's fields as they are from a device not paired", async () => {
  expect(await signedFields("/api/note", FIELDS)).toEqual(FIELDS);
});

it("signs a form's fields from a paired device, as hearth checks them", async () => {
  const keys = await deviceKeys();
  await keepPairing({ device: "4", key: keys.privateKey });
  const { [SIGNED]: signed = "", ...sent } = await signedFields(
    "/api/note",
    FIELDS,
  );
  expect(sent).toEqual(FIELDS);
  const [device, at, nonce = "", signedBy = ""] = signed.split(".");
  expect(device).toBe("4");
  const text = signedText("/api/note", "4", Number(at), nonce, FIELDS);
  expect(await checks(await publicKey(keys), text, signedBy)).toBe(true);
});
