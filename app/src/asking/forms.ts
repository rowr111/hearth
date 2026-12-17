// Sending a page's forms to hearth, and what hearth says back.

import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import type { Part } from "../data/shared";
import {
  askAgain,
  dataPath,
  type PageData,
  remember,
  rememberAgain,
} from "./asking";
import { fetchThrough } from "./fetching";
import { signedFields } from "./signing";

// What hearth says to a form: done, with what to say, and at the front door an
// invite's link (shown once), a friend's note's id and what to say once it is
// checked, or a paired device's id; or why it would not, as a sentence.
export type Outcome =
  | {
      said: string;
      link?: string;
      letter?: number;
      checked?: string;
      device?: string;
    }
  | { refused: Part[] };

// Send a form's `fields` to `path`, going on to `then` once it is done (as when a
// question is answered); resolves to whether it was done.
export type Act = (
  path: string,
  fields: Record<string, string>,
  then?: string,
) => Promise<boolean>;

// What a page's forms take from its data: its token, what to say when hearth cannot
// be reached, and whether they are signed.
export type FormsPage = { token: string; trouble: string; signs?: boolean };

// A page's forms: what hearth said to the last one (`outcome`), whether one is
// being sent, and `act`, which sends one with the page's token, signed if the page
// `signs` (the owner's, at the front door). Once one is done, what hearth said is
// shown with the page's data asked again; or, with `then`, the data there is
// fetched before the page goes there, if the visitor is still where they sent it,
// and what hearth said stays through that move (it goes with any other). Every
// other saved answer is asked again too, as a form may change any page.
export function useForms(data: PageData, page: FormsPage | undefined) {
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [sending, setSending] = useState(false);
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const address = pathname + search;
  const seen = useRef(address);
  const moved = useRef(false);
  useEffect(() => {
    if (seen.current === address) {
      return;
    }
    seen.current = address;
    if (moved.current) {
      moved.current = false;
    } else {
      setOutcome(null);
    }
  }, [address]);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const act: Act = async (to, fields, then) => {
    if (!page) {
      return false;
    }
    // Whether the visitor is still where they sent the form from.
    const from = seen.current;
    const stayed = () => mounted.current && seen.current === from;
    setSending(true);
    const sent = page.signs ? await signedFields(to, fields) : fields;
    const said = await send(to, { token: page.token, ...sent }, page.trouble);
    const done = "said" in said;
    if (done && then !== undefined && stayed()) {
      const query = then.split("?")[1] ?? "";
      const there = dataPath(data, new URLSearchParams(query));
      rememberAgain(there);
      await remember(there);
      if (stayed()) {
        moved.current = true;
        navigate(then, { replace: true });
      }
    } else {
      const asked = askAgain(dataPath(data, new URLSearchParams(search)));
      if (done) {
        rememberAgain();
        await asked;
      }
    }
    setSending(false);
    setOutcome(said);
    return done;
  };
  return { outcome, sending, act };
}

// A page's several forms, each by its `key`: `actFrom(key)` sends from one, and
// `saidTo(key)` is what hearth said to it, if it was the one sent last.
export type SeveralForms<K> = {
  actFrom: (key: K) => Act;
  saidTo: (key: K) => Outcome | null;
  sending: boolean;
};

export function useSeveralForms<K>(
  data: PageData,
  page: FormsPage | undefined,
): SeveralForms<K> {
  const { outcome, sending, act } = useForms(data, page);
  const [sentFrom, setSentFrom] = useState<{ key: K }>();
  return {
    actFrom: (key) => (path, fields, then) => {
      setSentFrom({ key });
      return act(path, fields, then);
    },
    saidTo: (key) => (sentFrom?.key === key ? outcome : null),
    sending,
  };
}

// POST a form's `fields` to `path` as JSON, and give what hearth said, or `trouble`
// if it cannot be reached or its answer cannot be read.
export async function send(
  path: string,
  fields: Record<string, string>,
  trouble: string,
): Promise<Outcome> {
  try {
    const response = await fetchThrough(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(fields),
    });
    const answer = await response.json();
    if (response.ok && typeof answer?.said === "string") {
      const said: Extract<Outcome, { said: string }> = { said: answer.said };
      if (typeof answer.link === "string") {
        said.link = answer.link;
      }
      if (
        typeof answer.letter === "number" &&
        typeof answer.checked === "string"
      ) {
        said.letter = answer.letter;
        said.checked = answer.checked;
      }
      if (typeof answer.device === "string") {
        said.device = answer.device;
      }
      return said;
    }
    if (Array.isArray(answer?.refused)) {
      return { refused: answer.refused };
    }
  } catch {
    // Said below.
  }
  return { refused: [trouble] };
}
