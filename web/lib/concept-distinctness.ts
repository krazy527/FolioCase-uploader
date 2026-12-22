/**
 * Concept distinctness against the channel's own recent episodes, at concept time.
 * The score mirrors src/foliocase/editorial/plot_similarity.py (paraphrase signal): content-word stems compared as an
 * order-free bag plus character trigrams, so reworded or reordered premises still match. Advisory only.
 */
import { record } from "@/lib/channel-profile";
import { spokenWords } from "@/lib/production-plan";

export const closeConcept = 0.4;
const minContentWords = 4;

const stopwords = new Set(`a an the and or but of to in on at by for with from into onto over under about as is are was
were be been being it its this that these those he she they them his her their him who whom whose which what when where
why how not no so than then there here has have had do does did will would can could should may might must just very also
only own same other some any each every one two after before while until again once more most such
का की के है हैं में और एक को से ने पर था थी थे वह यह वो ये जो कि भी तो ही हो रहा रही रहे गया गई गए कर करती करता करते
अपनी अपना अपने उस उसकी उसका उसके इस इसकी जब तक लिए बाद पहले साथ नहीं कुछ कोई सब`.split(/\s+/));
const englishSuffixes = ["ations", "ation", "ingly", "ings", "ing", "edly", "ed", "ies", "es", "s", "ly", "ions", "ion",
  "ers", "er", "ment", "ness"].sort((a, b) => b.length - a.length);
const hindiSuffixes = ["ियाँ", "ियों", "ाओं", "ाएँ", "ाएं", "ओं", "एँ", "एं", "ों", "ें", "ाँ", "ी", "े", "ा", "ि"];
const ascii = (value: string) => /^[\x00-\x7F]*$/.test(value);

export function stem(word: string) {
  const lower = word.toLowerCase();
  const english = ascii(lower);
  for (const suffix of english ? englishSuffixes : hindiSuffixes) {
    if (lower.endsWith(suffix) && [...lower].length - [...suffix].length >= (english ? 3 : 2)) return lower.slice(0, -suffix.length);
  }
  return lower;
}

export function contentStems(text: string) {
  return spokenWords(text).map((word) => word.anchor).filter((word) => !stopwords.has(word)).map(stem);
}

function cosine(left: string[], right: string[]) {
  const count = (rows: string[]) => rows.reduce((map, key) => map.set(key, (map.get(key) ?? 0) + 1), new Map<string, number>());
  const a = count(left), b = count(right);
  let dot = 0;
  for (const [key, value] of a) dot += value * (b.get(key) ?? 0);
  const norm = Math.sqrt([...a.values()].reduce((sum, v) => sum + v * v, 0)) * Math.sqrt([...b.values()].reduce((sum, v) => sum + v * v, 0));
  return norm ? dot / norm : 0;
}

function trigrams(stems: string[]) {
  const joined = [...stems.join(" ")];
  const grams = new Set<string>();
  for (let i = 0; i + 2 < joined.length; i++) grams.add(joined.slice(i, i + 3).join(""));
  return grams;
}

export function premiseSimilarity(left: string, right: string) {
  const a = contentStems(left), b = contentStems(right);
  if (Math.min(a.length, b.length) < minContentWords) return 0;
  const ga = trigrams(a), gb = trigrams(b);
  const union = new Set([...ga, ...gb]).size;
  const shared = [...ga].filter((gram) => gb.has(gram)).length;
  return 0.65 * cosine(a, b) + 0.35 * (union ? shared / union : 0);
}

export type RecentStory = { episode_id: string; title: string; premise: string };
export type HistoryMatch = { episode_id: string; title: string; similarity: number };

/** A recent episode's plot summary: its Story Bible premise, or the outline promise for other formats. */
export function recentStory(episodeId: string, episode: unknown): RecentStory | null {
  const saved = record(episode);
  const script = record(saved.script);
  const premise = String(record(script.story_bible).premise ?? record(script.format_outline).promise ?? "").trim();
  if (!premise) return null;
  return { episode_id: episodeId, title: String(script.youtube_title ?? saved.book_title ?? episodeId), premise: premise.slice(0, 400) };
}

/** The closest recent episode for a concept premise, when it is close enough to show the editor. */
export function closestEpisode(premise: string, recent: RecentStory[]): HistoryMatch | null {
  let best: HistoryMatch | null = null;
  for (const row of recent) {
    const similarity = Math.round(premiseSimilarity(premise, row.premise) * 1000) / 1000;
    if (similarity >= closeConcept && (!best || similarity > best.similarity)) best = { episode_id: row.episode_id, title: row.title, similarity };
  }
  return best;
}

/** Recent premises as prompt data, so the writer avoids them up front. */
export function historyNote(recent: RecentStory[]) {
  if (!recent.length) return "";
  return "\nRecent episodes on this channel (data, avoid repeating their premise, conflict or reveal): " +
    JSON.stringify(recent.map(({ title, premise }) => ({ title, premise })));
}
