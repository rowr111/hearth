// Sending a page's forms to hearth, and what hearth says back.

import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import type { FormsData, Part } from "../data/shared";
import {
  askAgain,
  dataPath,
  type PageData,
  remember,
  rememberAgain,
} from "./asking";
import {
  answerLater,
  fetchThrough,
  type Queued,
  StillQueued,
} from "./fetching";
import { signedFields } from "./signing";

// What hearth says to a form: done, with what to say, and at the front door an
// invite's link (shown once), a friend's note's id and what to say once it is
// checked, or a paired device's id; at the front door, that it is queued for a
// hearth that has not answered yet; or why it would not, as a sentence.
export type Outcome =
  | {
      said: string;
      link?: string;
      checked?: { letter: number; said: string };
      device?: string;
    }
  | Queued
  | { refused: Part[] };

// Send a form's `fields` to `path`, going on to `then` once it is sent (as when a
// question is answered); resolves to whether it was sent: done, or queued at the
// front door.
export type Act = (
  path: string,
  fields: Record<string, string>,
  then?: string,
) => Promise<boolean>;

// A page's forms: what hearth said to the last one (`outcome`), whether one is
// being sent, and `act`, which sends one with the page's token, signed if the page
// `signs` (the owner's, at the front door). Once one is sent, what hearth said is
// shown with the page's data asked again; or, with `then`, the data there is
// fetched before the page goes there, if the visitor is still where they sent it,
// and what hearth said stays through that move (it goes with any other). Every
// other saved answer is asked again too, as a form may change any page. One still
// queued at the front door is asked after while the visitor stays.
export function useForms(data: PageData, page: FormsData | undefined) {
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [sending, setSending] = useState(false);
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const address = pathname + search;
  const seen = useRef(address);
  const moved = useRef(false);
  // Stops asking after a form still queued.
  const later = useRef<AbortController | null>(null);
  useEffect(() => {
    if (seen.current === address) {
      return;
    }
    seen.current = address;
    if (moved.current) {
      moved.current = false;
    } else {
      later.current?.abort();
      setOutcome(null);
    }
  }, [address]);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      later.current?.abort();
    };
  }, []);

  // Ask after the form queued as `queued` until hearth answers: what it says takes
  // the place of the waiting words, with the page's data at `shownAt` asked again
  // if it was done.
  function askAfter(queued: string, trouble: string, shownAt: string) {
    const stop = new AbortController();
    later.current = stop;
    void laterAnswer(queued, trouble, stop.signal)
      .then(async (said) => {
        if (said !== null && "said" in said) {
          rememberAgain();
          await askAgain(shownAt);
        }
        // Once the front door no longer has it, the waiting words stay.
        if (said !== null && !stop.signal.aborted) {
          setOutcome(said);
        }
      })
      .catch(() => {
        // Stopped.
      });
  }

  const act: Act = async (to, fields, then) => {
    if (!page) {
      return false;
    }
    later.current?.abort();
    // Whether the visitor is still where they sent the form from.
    const from = seen.current;
    const stayed = () => mounted.current && seen.current === from;
    setSending(true);
    const signed = page.signs ? await signedFields(to, fields) : fields;
    const said = await send(to, { token: page.token, ...signed }, page.trouble);
    const done = "said" in said;
    const sent = !("refused" in said);
    let shownAt = dataPath(data, new URLSearchParams(search));
    if (sent && then !== undefined && stayed()) {
      const query = then.split("?")[1] ?? "";
      const there = dataPath(data, new URLSearchParams(query));
      rememberAgain(there);
      await remember(there);
      if (stayed()) {
        moved.current = true;
        navigate(then, { replace: true });
        shownAt = there;
      }
    } else {
      const asked = askAgain(shownAt);
      if (done) {
        rememberAgain();
        await asked;
      }
    }
    setSending(false);
    setOutcome(said);
    if ("waiting" in said && stayed()) {
      askAfter(said.queued, page.trouble, shownAt);
    }
    return sent;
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
  page: FormsData | undefined,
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

// POST a form's `fields` to `path` as JSON, and give what hearth said; at the front
// door, that it is still queued, told to `onQueued` as soon as it is; or `trouble`
// if it cannot be reached or its answer cannot be read.
export async function send(
  path: string,
  fields: Record<string, string>,
  trouble: string,
  onQueued?: (answer: Queued) => Promise<void>,
): Promise<Outcome> {
  const asked = {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(fields),
  };
  try {
    return await outcomeOf(
      await fetchThrough(path, asked, undefined, onQueued),
      trouble,
    );
  } catch (error) {
    if (error instanceof StillQueued) {
      return error.answer;
    }
  }
  return { refused: [trouble] };
}

// hearth's answer to a form still queued at the front door as `queued`, once it
// comes (see answerLater): null if the front door no longer has it.
export async function laterAnswer(
  queued: string,
  trouble: string,
  signal: AbortSignal,
): Promise<Outcome | null> {
  const response = await answerLater(queued, signal);
  return response === null ? null : outcomeOf(response, trouble);
}

// What hearth said to a form in `response`, or `trouble` if it cannot be read.
async function outcomeOf(
  response: Response,
  trouble: string,
): Promise<Outcome> {
  try {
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
        said.checked = { letter: answer.letter, said: answer.checked };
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
