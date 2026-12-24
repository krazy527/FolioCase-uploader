/**
 * Portal-side Story Bible checks, run before an episode is queued so mistakes surface now rather than in M1.
 * Mirrors the main rules of src/foliocase/drafting/story_bible.py (validate_bible, validate_scene) and the mystery
 * gate. M1 stays the authority; this only catches problems earlier and explains them in plain words.
 */
import { storyCatalog } from "@/lib/story-profile";

export const bibleLimits = { characters: 8, speakers: 5, locations: 6, items: 12, clues: 10, turns: 3 } as const;
export const voiceRoles = ["female", "male", "male_firm"] as const;
const ID = /^[a-z][a-z0-9_]{0,31}$/;
const RESERVED = new Set(["narrator"]);

type Row = Record<string, unknown>;
const rows = (value: unknown): Row[] => Array.isArray(value) ? value.filter((row): row is Row => !!row && typeof row === "object") : [];
const text = (value: unknown) => typeof value === "string" ? value.trim() : "";
const list = (value: unknown) => Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];

function occurrences(narration: string, phrase: string) {
  if (!phrase) return 0;
  let count = 0;
  for (let at = narration.indexOf(phrase); at !== -1; at = narration.indexOf(phrase, at + phrase.length)) count++;
  return count;
}

/**
 * Whether ``phrase`` is spoken as whole words in ``narration``, spaces collapsed on both sides.
 * Mirrors story_bible.phrase_hits in Python, which M1's story review uses for clue lines.
 */
export function spokenPhrase(narration: string, phrase: string) {
  const squash = (value: string) => value.split(/\s+/u).filter(Boolean).join(" ");
  const wanted = squash(phrase);
  if (!wanted) return false;
  const escaped = wanted.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`(?<![\\p{L}\\p{N}_])${escaped}(?![\\p{L}\\p{N}_])`, "u").test(squash(narration));
}

export type SceneText = { narration?: string };

/** Every problem found, in reading order. An empty list means the Bible and scene links look consistent. */
export function bibleProblems(bible: unknown, scenes: SceneText[], sceneMeta: Row[], { mystery = false } = {}): string[] {
  const problems: string[] = [];
  const add = (message: string) => { if (!problems.includes(message)) problems.push(message); };
  const value = (bible && typeof bible === "object" ? bible : {}) as Row;
  const world = (value.world && typeof value.world === "object" ? value.world : {}) as Row;
  const seen = new Set<string>();
  const claim = (id: unknown, label: string) => {
    if (typeof id !== "string" || !ID.test(id) || RESERVED.has(id)) { add(`${label} needs a lowercase ID such as character_01 (not “narrator”).`); return; }
    if (seen.has(id)) add(`ID ${id} is used twice. Every ID in the Story Bible must be unique.`);
    seen.add(id);
  };
  const limit = (raw: unknown, label: string, max: number, optional = false) => {
    const words = text(raw);
    if (!words && !optional) add(`Enter ${label}.`);
    else if (words.length > max) add(`Keep ${label} within ${max} characters.`);
  };

  limit(value.premise, "the premise", 400);
  limit(world.summary, "the world summary", 400);
  const locations = rows(world.locations);
  if (!locations.length || locations.length > bibleLimits.locations) add(`Add 1-${bibleLimits.locations} locations.`);
  for (const place of locations) {
    claim(place.id, `Location ${text(place.name) || "?"}`);
    limit(place.name, `location ${String(place.id)}'s name`, 60);
    limit(place.visual_anchor, `location ${String(place.id)}'s visual anchor`, 200);
  }
  const characters = rows(value.characters);
  if (!characters.length || characters.length > bibleLimits.characters) add(`Add 1-${bibleLimits.characters} characters.`);
  let speakers = 0;
  for (const person of characters) {
    const name = text(person.name) || String(person.id ?? "a character");
    claim(person.id, `Character ${name}`);
    limit(person.name, `${name}'s name`, 45);
    limit(person.appearance_lock, `${name}'s stable appearance`, 300);
    if (!storyCatalog.character_roles.includes(String(person.role))) add(`Choose a role for ${name}.`);
    if (!storyCatalog.age_bands.includes(String(person.age_band))) add(`Choose an age band for ${name}.`);
    if (person.voice !== undefined && person.voice !== null) {
      speakers++;
      const role = (person.voice as Row)?.voice_role;
      if (!voiceRoles.includes(role as typeof voiceRoles[number])) add(`${name}'s voice needs a voice role: female, male or male_firm.`);
    }
  }
  if (characters.length && !characters.some((person) => person.role === "protagonist")) add("Mark one character as the protagonist.");
  if (speakers > bibleLimits.speakers) add(`Give voices to at most ${bibleLimits.speakers} speaking characters.`);
  for (const [key, label] of [["props", "Prop"], ["timeline", "Time"], ["setups", "Setup"]] as const) {
    const items = rows(value[key]);
    if (items.length > bibleLimits.items) add(`Use at most ${bibleLimits.items} ${key}.`);
    for (const item of items) claim(item.id, label);
  }
  const ids = {
    locations: new Set(locations.map((row) => String(row.id))),
    characters: new Set(characters.map((row) => String(row.id))),
    speakers: new Set(characters.filter((row) => row.voice).map((row) => String(row.id))),
    props: new Set(rows(value.props).map((row) => String(row.id))),
    times: new Set(rows(value.timeline).map((row) => String(row.id))),
  };

  const story = (value.mystery && typeof value.mystery === "object" ? value.mystery : null) as Row | null;
  const links = new Set([...rows(value.setups).map((row) => String(row.id)), ...rows(story?.clues).map((row) => String(row.id))]);
  scenes.forEach((scene, index) => {
    const number = index + 1;
    const meta = sceneMeta[index] ?? {};
    const narration = scene.narration ?? "";
    if (!ids.locations.has(String(meta.location_id))) add(`Scene ${number}: choose a location from the Story Bible.`);
    const present = list(meta.character_ids);
    for (const [key, allowed, label] of [["character_ids", ids.characters, "characters"], ["prop_ids", ids.props, "props"],
      ["setup_ids", links, "setups or clues"], ["payoff_ids", links, "setups or clues"]] as const) {
      const unknown = list(meta[key]).filter((item) => !allowed.has(item));
      if (unknown.length) add(`Scene ${number}: ${unknown.join(", ")} ${unknown.length > 1 ? "are" : "is"} not among the Story Bible ${label}.`);
    }
    if (meta.time_id !== undefined && meta.time_id !== "" && !ids.times.has(String(meta.time_id))) add(`Scene ${number}: choose a time from the timeline.`);
    if (meta.mood !== undefined && meta.mood !== "" && !storyCatalog.moods.includes(String(meta.mood))) add(`Scene ${number}: choose a supported mood.`);
    const turns = rows(meta.dialogue_turns);
    if (turns.length > bibleLimits.turns) add(`Scene ${number}: use up to ${bibleLimits.turns} dialogue lines.`);
    for (const turn of turns) {
      const speaker = String(turn.character_id);
      if (!ids.speakers.has(speaker)) add(`Scene ${number}: ${speaker} speaks but has no voice in the Story Bible.`);
      else if (!present.includes(speaker)) add(`Scene ${number}: list ${speaker} among the scene's characters.`);
      if (occurrences(narration, text(turn.text)) !== 1) add(`Scene ${number}: copy each dialogue line exactly once from the narration.`);
    }
    for (const state of rows(meta.character_states)) {
      if (!present.includes(String(state.character_id))) add(`Scene ${number}: a character state names ${String(state.character_id)}, who is not in the scene.`);
    }
  });

  if (mystery || story) {
    if (!story) add("A mystery needs a central question, clues and a reveal.");
    else {
      limit(story.central_question, "the central question", 200);
      limit(story.stakes, "the stakes", 200);
      limit(story.payoff, "the payoff", 300);
      const clues = rows(story.clues);
      if (!clues.length || clues.length > bibleLimits.clues) add(`Add 1-${bibleLimits.clues} clues.`);
      for (const clue of clues) {
        claim(clue.id, "A clue");
        const planted = Number(clue.planted_scene_id);
        if (clue.kind !== "clue" && clue.kind !== "red_herring") add(`Clue ${String(clue.id)}: choose clue or red herring.`);
        limit(clue.description, `clue ${String(clue.id)}'s description`, 200);
        if (!Number.isInteger(planted) || planted < 1 || planted > scenes.length) add(`Clue ${String(clue.id)}: choose the scene where it is planted.`);
        else if (!text(clue.evidence)) add(`Clue ${String(clue.id)}: quote the exact words the listener hears in scene ${planted}.`);
        else if (!spokenPhrase(scenes[planted - 1].narration ?? "", text(clue.evidence))) {
          add(`Clue ${String(clue.id)}: its evidence must be quoted exactly, as whole words, from scene ${planted}'s narration.`);
        }
      }
      const reveal = (story.reveal && typeof story.reveal === "object" ? story.reveal : {}) as Row;
      const revealScene = Number(reveal.scene_id);
      if (!Number.isInteger(revealScene) || revealScene < 1 || revealScene > scenes.length) add("Choose the scene of the reveal.");
      limit(reveal.explanation, "the reveal explanation", 400);
      const cited = list(reveal.clue_ids);
      const defined = new Set(clues.map((clue) => String(clue.id)));
      if (!cited.length || cited.some((id) => !defined.has(id))) add("The reveal must cite clues defined in the clue list.");
      const fair = clues.filter((clue) => clue.kind === "clue" && Number(clue.planted_scene_id) < revealScene);
      if (Number.isInteger(revealScene) && fair.length < 2) add("Plant at least two real clues before the reveal scene.");
    }
  }
  return problems;
}
