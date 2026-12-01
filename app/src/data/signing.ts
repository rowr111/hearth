// Signing the owner's forms at the front door on the device they are sent from, so
// hearth knows they are the owner's (see hearth's frontdoor/devices.py): with a key
// made from the code hearth prints to pair the device, kept in the browser's own
// database for the front door's pages, where the app can sign with it but never
// read it back, and which never leaves the device.

// Where the form that pairs a device is sent, and the field a form's signature
// goes in.
export const PAIR = "/api/pair";
export const SIGNED = "signed";

// A device's id for the form that pairs it, which has none yet.
export const PAIRING_DEVICE = "0";

// What a code is not made of (RFC 4648's base32), and what may be typed for what
// it has: a zero for an O, a one for an I, an eight for a B.
const NOT_BASE32 = /[^A-Z2-7]/g;
const MISTAKEN: Record<string, string> = { "0": "O", "1": "I", "8": "B" };

// What every signed text begins with, as in hearth's.
const SIGNED_FOR = "hearth owner form\n";

// Where the pairing is kept: the database, its one store, and the pairing's name
// in it.
const DATABASE = "hearth";
const STORE = "device";
const PAIRING = "pairing";

// This device's pairing: its id, as hearth knows it, and its key.
export type Pairing = { device: string; key: CryptoKey };

// Whether this browser can keep a key and sign with it: not without a database for
// pages, nor without its cryptography, which it has only on a secure page (over
// HTTPS, or on the machine it runs on).
export function canSign(): boolean {
  return (
    typeof indexedDB !== "undefined" && globalThis.crypto?.subtle !== undefined
  );
}

// A code as typed: its letters and digits, in capitals, each mistaken one taken
// for what it is, and anything else (spaces, hyphens) left out.
export function typedCode(typed: string): string {
  return typed
    .toUpperCase()
    .replace(/[018]/g, (mistaken) => MISTAKEN[mistaken] ?? mistaken)
    .replace(NOT_BASE32, "");
}

// The key a code makes: for signing alone, and never read back.
export function codeKey(code: string): Promise<CryptoKey> {
  return crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(typedCode(code)),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
}

// What a device signs for a form sent to `path`, by `device`, at `at`
// (milliseconds since 1970, by its clock), with the one-time number `nonce`, of the
// form's `fields`, the signature left out, as hearth's signed_text makes it: its
// fields by name, in the order of their UTF-8, each name and value written as its
// length in bytes, a colon, and itself.
export function signedText(
  path: string,
  device: string,
  at: number,
  nonce: string,
  fields: Record<string, string>,
): Uint8Array<ArrayBuffer> {
  const encoder = new TextEncoder();
  const parts = [
    encoder.encode(`${SIGNED_FOR}${path}\n${device}\n${at}\n${nonce}\n`),
  ];
  const names = Object.keys(fields)
    .map((name) => ({ name, encoded: encoder.encode(name) }))
    .sort((a, b) => compareBytes(a.encoded, b.encoded));
  for (const { name } of names) {
    for (const part of [name, fields[name]]) {
      const encoded = encoder.encode(part);
      parts.push(encoder.encode(`${encoded.length}:`), encoded);
    }
  }
  const text = new Uint8Array(
    parts.reduce((sum, part) => sum + part.length, 0),
  );
  let offset = 0;
  for (const part of parts) {
    text.set(part, offset);
    offset += part.length;
  }
  return text;
}

// The signature of a form sent to `path` with `fields`, by `device`, with `key`:
// the device, when, a one-time number and the signature itself, as hearth reads it.
export async function signature(
  key: CryptoKey,
  path: string,
  device: string,
  fields: Record<string, string>,
  at = Date.now(),
  nonce = base64url(crypto.getRandomValues(new Uint8Array(16))),
): Promise<string> {
  const text = signedText(path, device, at, nonce, fields);
  const signed = await crypto.subtle.sign("HMAC", key, text);
  return `${device}.${at}.${nonce}.${base64url(new Uint8Array(signed))}`;
}

// A form's fields as sent to `path` from this device: signed, if it is paired; as
// they are, if not, or if it cannot sign, for hearth to refuse, saying why.
export async function signedFields(
  path: string,
  fields: Record<string, string>,
): Promise<Record<string, string>> {
  const pairing = await keptPairing();
  if (pairing === null) {
    return fields;
  }
  try {
    return {
      ...fields,
      [SIGNED]: await signature(pairing.key, path, pairing.device, fields),
    };
  } catch {
    return fields;
  }
}

// This device's pairing, if it is paired, and can sign.
export async function keptPairing(): Promise<Pairing | null> {
  if (!canSign()) {
    return null;
  }
  try {
    const kept = await inStore("readonly", (store) => store.get(PAIRING));
    return isPairing(kept) ? kept : null;
  } catch {
    return null;
  }
}

// Keep this device's pairing, in place of any before it.
export async function keepPairing(pairing: Pairing): Promise<void> {
  await inStore("readwrite", (store) => store.put(pairing, PAIRING));
}

// Whether what was kept is a pairing.
function isPairing(kept: unknown): kept is Pairing {
  return (
    typeof kept === "object" &&
    kept !== null &&
    typeof (kept as Pairing).device === "string" &&
    (kept as Pairing).key instanceof CryptoKey
  );
}

// What `use` asks of the store, in a transaction of `mode`, once it is done.
async function inStore<T>(
  mode: IDBTransactionMode,
  use: (store: IDBObjectStore) => IDBRequest<T>,
): Promise<T> {
  const database = await new Promise<IDBDatabase>((resolve, reject) => {
    const opening = indexedDB.open(DATABASE, 1);
    opening.onupgradeneeded = () => opening.result.createObjectStore(STORE);
    opening.onsuccess = () => resolve(opening.result);
    opening.onerror = () => reject(opening.error);
  });
  return new Promise<T>((resolve, reject) => {
    const transaction = database.transaction(STORE, mode);
    const request = use(transaction.objectStore(STORE));
    transaction.oncomplete = () => {
      database.close();
      resolve(request.result);
    };
    transaction.onerror = transaction.onabort = () => {
      database.close();
      reject(transaction.error);
    };
  });
}

// Which of two texts' UTF-8 comes first, byte by byte, as hearth sorts them.
function compareBytes(a: Uint8Array, b: Uint8Array): number {
  for (const [i, byte] of a.entries()) {
    const other = b[i];
    if (other === undefined) {
      return 1;
    }
    if (byte !== other) {
      return byte - other;
    }
  }
  return a.length - b.length;
}

// Bytes in base64url, with no padding.
function base64url(bytes: Uint8Array): string {
  return btoa(String.fromCharCode(...bytes))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replace(/=+$/, "");
}
