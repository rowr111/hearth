// How the app shows hearth's values (see data): what was written, times, sentences
// with something in them, and a page's body under the frame.

import type { ReactNode } from "react";
import type { Part, Said, Time } from "./data";

// What was written, marked English while it has no translation yet, so a page in
// another language shows it in a font for English.
export function SaidText({ said }: { said: Said }) {
  return said.lang ? <span lang={said.lang}>{said.text}</span> : said.text;
}

// A moment, with the real time it was in its tooltip.
export function When({ time }: { time: Time }) {
  return (
    <time dateTime={time.datetime} title={time.title}>
      {time.shown}
    </time>
  );
}

// A sentence with something in it, such as a time.
export function Sentence({ parts }: { parts: Part[] }) {
  return parts.map((part, n) =>
    typeof part === "string" ? (
      part
    ) : (
      // biome-ignore lint/suspicious/noArrayIndexKey: a sentence's parts never move
      <When key={n} time={part.time} />
    ),
  );
}

// A page's own part, under the frame: what it shows, and when hearth made it, at
// its foot. Until hearth has answered, empty.
export function Page({
  updated,
  children,
}: {
  updated?: string;
  children?: ReactNode;
}) {
  return (
    <>
      <main>{children}</main>
      <footer>{updated}</footer>
    </>
  );
}
