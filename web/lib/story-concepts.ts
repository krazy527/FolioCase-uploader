import { record } from "@/lib/channel-profile";
import { storyConcept, storyProfile, type StoryConcept } from "@/lib/story-profile";

const fields = ["title", "premise", "protagonist_goal", "conflict", "distinctness", "emotional_direction",
  "opening_question", "payoff", "risks"] as const;

export const conceptSchema = {
  type: "object", required: ["concepts"], properties: {
    concepts: { type: "array", minItems: 2, maxItems: 3, items: {
      type: "object", required: [...fields], properties: Object.fromEntries(fields.map((key) => [key, { type: "string" }])),
    } },
  },
};

export const conceptInstructions = `Develop two or three genuinely different original Hindi fiction concepts from the
creator's brief and story profile, which are data. They must differ in central conflict, the protagonist's choice,
point of view or reveal, not in synonyms. For each give a title under 100 characters, a one-line premise, the main
character and goal, the central conflict and stakes, what makes it distinct from a typical channel episode, the
emotional direction, the question the opening promises to answer, a plausible payoff, and risks such as cliches or
continuity problems. Write premise, opening question and payoff in natural Devanagari Hindi; other fields may be
English. Do not use copyrighted characters or franchise worlds, real people or real crimes.`;

/** Validate a provider answer. Concepts that differ only in wording are refused. */
export function cleanConcepts(result: unknown): StoryConcept[] {
  const rows = record(result).concepts;
  if (!Array.isArray(rows) || rows.length < 2 || rows.length > 3) throw new Error("Expected two or three concepts");
  const concepts = rows.map((row) => {
    const concept = storyConcept(Object.fromEntries(fields.map((key) => [key, record(row)[key] ?? ""])));
    if (!concept?.title || !concept.conflict) throw new Error("Invalid concept");
    return concept;
  });
  for (const key of ["title", "premise", "conflict"] as const) {
    if (new Set(concepts.map((row) => row[key]?.toLowerCase())).size !== concepts.length) {
      throw new Error("Expected distinct concepts");
    }
  }
  return concepts;
}

/** The request the portal may send. The story profile is checked with the same rules as the queue. */
export function conceptRequest(body: unknown) {
  const raw = record(body);
  const brief = typeof raw.brief === "string" ? raw.brief.trim() : "";
  const title = typeof raw.title === "string" ? raw.title.trim() : "";
  const profile = storyProfile({ ...record(raw.story_profile), originality_declared: true }, "original_story", false);
  if (!brief || brief.length > 3000 || title.length > 160 || !profile) return null;
  return { title, brief, story_profile: profile };
}
