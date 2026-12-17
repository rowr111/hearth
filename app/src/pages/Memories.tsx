// The Memories page: what it keeps for good and what it remembers most just now,
// each with how strong it is ("vivid"; for the owner a number too, which hearth
// leaves out of the public view). Looking does not count as recalling.

import { MEMORIES_DATA } from "../asking/api";
import type { Memories as MemoriesData, MemoryItem } from "../data/memories";
import { AskedPage, ListedSection, Sentence, Status } from "../shown/shown";

export function Memories() {
  return (
    <AskedPage<MemoriesData> data={MEMORIES_DATA}>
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
      <Status>{memory.notes}</Status>
      <Status>{memory.gist}</Status>
    </>
  );
}
