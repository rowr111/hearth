// The Memories page: what it keeps for good, and what it remembers most just now,
// each with how strong it is in a word ("vivid"), and for the owner as a number
// too (hearth leaves the number out of the public view). Looking does not count as
// recalling.

import {
  ASK_EVERY_MS,
  type Memories as MemoriesData,
  type MemoryItem,
  useAsked,
} from "../data";
import { ListedSection, Page, Sentence, Status } from "../shown";

export function Memories() {
  const shown = useAsked<MemoriesData>("/api/memories", ASK_EVERY_MS);
  if (!shown) {
    return <Page />;
  }
  return (
    <Page updated={shown.updated}>
      <ListedSection
        className="memories kept"
        listed={shown.kept}
        show={(memory) => <Memory memory={memory} />}
      />
      <ListedSection
        className="memories"
        listed={shown.strongest}
        show={(memory) => <Memory memory={memory} />}
      />
    </Page>
  );
}

// A memory: how strong it is, when, and what; how often it happened and how it
// felt; and the few words it is half remembered as.
function Memory({ memory }: { memory: MemoryItem }) {
  return (
    <>
      {memory.strength && (
        <>
          <span className="strength">{memory.strength}</span>{" "}
        </>
      )}
      <span className="hint">{memory.hint}</span>{" "}
      <Sentence parts={memory.parts} />
      <Status text={memory.notes} />
      <Status text={memory.gist} />
    </>
  );
}
