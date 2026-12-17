// The Memories page: what it keeps for good, and what it remembers most just now,
// each with how strong it is in a word ("vivid"), and for the owner as a number
// too (hearth leaves the number out of the public view). Looking does not count as
// recalling.

import type { Memories as MemoriesData, MemoryItem } from "../data/memories";
import { AskedPage, ListedSection, Sentence, Status } from "../shown/shown";

export function Memories() {
  return (
    <AskedPage<MemoriesData> path="/api/memories">
      {({ kept, strongest }) => (
        <>
          <ListedSection
            className="memories kept"
            listed={kept}
            show={(memory) => <Memory memory={memory} />}
          />
          <ListedSection
            className="memories"
            listed={strongest}
            show={(memory) => <Memory memory={memory} />}
          />
        </>
      )}
    </AskedPage>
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
