export type Scene = Record<string, unknown> & {
  pronunciations?: import("@/lib/production-plan").Pronunciation[];
  voice_dictionary?: Record<string, string>;
  scene_id: number;
  chapter?: string;
  narration?: string;
  visual_prompt?: string;
};

export type SceneBeat = Record<string, unknown> & { beat_id: string; speaker?: string; text: string };

export type SceneFinding = {
  key: string;
  label: string;
  issue: string;
  suggestion: string;
  quotedLine?: string;
};

export type SceneRepair = { segments: string[]; summary: string; model: string };
export type RepairContext = { title?: string; author?: string; openingMode?: string; spine?: Record<string, unknown> };

export const NARRATION_LIMIT = 10_000;
export const REPAIR_INSTRUCTION_LIMIT = 1_000;

export function narrationText(text: string) {
  return text.trim().replace(/\s+/g, " ");
}

export function addsSpokenScaffolding(before: string, after: string) {
  const cues = /(?<![\p{L}\p{M}\p{N}_])(?:सोचिए|सोचिये|सोचो|समझिए|समझिये|समझो|मान\s+(?:लीजिए|लीजिये|लो|लें)|कल्पना\s+(?:कीजिए|कीजिये|करो|करें)|काल्पनिक|कल्पित|sochiye|sochie|samajhiye|samjhiye|kalpanik|imagine|suppose|fictional|hypothetical)(?![\p{L}\p{M}\p{N}_])/giu;
  const phrases = (text: string) => narrationText(text.normalize("NFKC").toLowerCase()).match(cues) ?? [];
  const available = new Map<string, number>();
  for (const phrase of phrases(before)) available.set(phrase, (available.get(phrase) ?? 0) + 1);
  for (const phrase of phrases(after)) {
    const count = available.get(phrase) ?? 0;
    if (!count) return true;
    available.set(phrase, count - 1);
  }
  return false;
}

export function isExampleFramingFinding(finding: Record<string, unknown>) {
  return (finding.claim_trace as { kind?: string } | undefined)?.kind === "original_example";
}

export function applyScenePatches(original: string[], patches: unknown, quotedLine = ""): string[] | null {
  if (!Array.isArray(patches) || patches.length > 2) return null;
  const edits: { segment: number; start: number; end: number; replacement: string }[] = [];
  const word = /[\p{L}\p{M}\p{N}]/u;
  for (const patch of patches) {
    if (!patch || !Number.isInteger(patch.segment) || patch.segment < 1 || patch.segment > original.length ||
        typeof patch.before !== "string" || typeof patch.after !== "string") return null;
    const segment = patch.segment - 1;
    const before = narrationText(patch.before);
    const after = narrationText(patch.after);
    const text = original[segment];
    const start = text.indexOf(before);
    if (!before || before.length > 360 || after.length > Math.min(360, before.length + 180) ||
        /[।!?]+\s+\S|\.(?=\s+\S)/u.test(before) ||
        start < 0 || text.indexOf(before, start + 1) !== -1 ||
        (word.test(before[0]) && word.test(text[start - 1] || "")) ||
        (word.test(before.at(-1) || "") && word.test(text[start + before.length] || "")) ||
        /\[[^\]]+\]/u.test(after)) return null;
    edits.push({ segment, start, end: start + before.length, replacement: after });
  }
  if (edits.length && quotedLine) {
    const quoteStart = original.join(" ").indexOf(quotedLine);
    const touchesQuote = edits.some(({ segment, start, end }) => {
      const offset = original.slice(0, segment).reduce((size, text) => size + text.length + 1, 0);
      return offset + start < quoteStart + quotedLine.length && offset + end > quoteStart;
    });
    if (quoteStart === -1 || !touchesQuote) return null;
  }
  const result = [...original];
  edits.sort((a, b) => b.segment - a.segment || b.start - a.start);
  for (let i = 0; i < edits.length; i++) {
    const { segment, start, end, replacement } = edits[i];
    if (i > 0 && edits[i - 1].segment === segment && end > edits[i - 1].start) return null;
    result[segment] = result[segment].slice(0, start) + replacement + result[segment].slice(end);
  }
  const cleaned = result.map(narrationText);
  return cleaned.every(Boolean) && cleaned.join(" ").length <= NARRATION_LIMIT ? cleaned : null;
}

export function alignedSceneBeats(scene: Scene): SceneBeat[] {
  const beats = scene.beats;
  if (!Array.isArray(beats) || beats.length < 1 || beats.length > 7 ||
      beats.some((beat) => !beat || typeof beat.beat_id !== "string" || typeof beat.text !== "string" || !beat.text.trim()) ||
      narrationText(beats.map((beat) => beat.text).join(" ")) !== narrationText(scene.narration || "")) return [];
  return beats;
}

export function savedSceneBeats(stored: Scene, edited: Scene) {
  const before = alignedSceneBeats(stored);
  const after = alignedSceneBeats(edited);
  if (!before.length || before.length !== after.length ||
      before.some((beat, index) => beat.beat_id !== after[index].beat_id)) return stored.beats;
  return before.map((beat, index) => ({ ...beat, text: after[index].text }));
}


/** The speech segments a repair works on: one per aligned beat, or the whole narration. */
export function repairSegments(scene: Scene) {
  const beats = alignedSceneBeats(scene);
  return beats.length ? beats.map(({ speaker, text }) => ({ speaker: speaker || "narrator", text }))
    : [{ text: scene.narration || "" }];
}

/** The /api/scene-repair request for one finding; shared by the repair dialog and the auto-repair pass. */
export function repairRequest(scene: Scene, finding: SceneFinding, context: { previous?: string; next?: string;
  sources?: unknown; episode: RepairContext; instruction?: string }) {
  const beats = alignedSceneBeats(scene);
  return {
    sceneId: scene.scene_id, chapter: scene.chapter, issue: finding.issue.slice(0, 2_000),
    quotedLine: finding.quotedLine, episode: context.episode, visualBasis: scene.visual_basis,
    storyDisclosure: scene.story_disclosure,
    hookSentenceCount: scene.hook_sentence_count,
    protectedLines: [...beats.filter((beat) => beat.purpose === "qualification").map((beat) => beat.text), scene.visual_anchor],
    suggestedFix: finding.suggestion, instruction: context.instruction ?? "", segments: repairSegments(scene),
    previous: context.previous?.slice(-450), next: context.next?.slice(0, 450), sources: context.sources,
  };
}

/** A scene with repaired segments applied to its narration and aligned beats. */
export function sceneWithSegments(scene: Scene, segments: string[]): Scene {
  const beats = alignedSceneBeats(scene);
  return { ...scene, narration: segments.join(" "),
    ...(beats.length ? { beats: beats.map((beat, index) => ({ ...beat, text: segments[index] })) } : {}) };
}
