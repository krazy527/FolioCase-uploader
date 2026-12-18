import { authoredQueueEntry } from "@/lib/authored-queue";
import { record } from "@/lib/channel-profile";

export const example = {
  preset: "original_story",
  input_kind: "authored",
  title: "आखिरी चिट्ठी",
  author: "मीरा शर्मा",
  category: "Drama",
  rights_reference: "Original work by Meera Sharma",
  editorial_notes: "एक डाकिए की आखिरी डिलीवरी।",
  scenes: [
    {
      chapter: "लिफाफा",
      narration: "रिटायरमेंट के दिन रामू काका के थैले में बस एक चिट्ठी बची थी। उस पर पता था उन्हीं के घर का।",
      visual_prompt: "An elderly Indian postman in khaki studies a blue envelope outside a yellow house at sunset."
    },
    {
      chapter: "घर वापसी",
      narration: "अंदर पूरे मोहल्ले के दस्तख़त थे। नीचे लिखा था, काका, कल से चाय पीने आना। खाली हाथ भी आ सकते हो।",
      visual_prompt: "The same postman smiles through tears holding the opened blue envelope as neighbours bring tea."
    }
  ]
};

export const aiPrompt = `Meri story ko is example ke format mein ek valid JSON object bana kar do. Sirf JSON do, bina Markdown ya comments ke.
Pehle author aur rights_reference mujhse poochho agar maine nahi diye. Example ke credits ya rights copy mat karna.
preset aur input_kind same rakho. Title (160), author (120), category (60), rights_reference (1000) zaroor do. editorial_notes (2000) optional hai. Limits characters mein hain.
Story ko 2–24 scenes mein baanto. Har scene mein chapter (50), narration (4000) aur English visual_prompt (600) do. Narration mein sirf bolne wali lines rakho, meri final script ke shabd aur order mat badlo. Har visual mein characters aur location consistent rakho.

${JSON.stringify(example, null, 2)}

Author:
Rights reference:
Meri story:`;

export function parseEpisode(text: string, kids: boolean) {
  let value: unknown;
  try {
    value = JSON.parse(text.trim().replace(/^```(?:json)?\s*([\s\S]*?)\s*```$/i, "$1"));
  } catch {
    throw new Error("Invalid JSON. Check quotes, commas and closing brackets.");
  }
  const draft = record(value);
  if (JSON.stringify(value).length > 130_000) throw new Error("Episode exceeds 130,000 characters.");
  const scenes = draft.scenes;
  if (draft.input_kind === "brief" || !Array.isArray(scenes) || scenes.length < 2 || scenes.length > 24)
    throw new Error("Provide one complete episode with 2–24 scenes.");
  function check(row: Record<string, unknown>, key: string, max: number, prefix = "") {
    const field = row[key];
    if (typeof field !== "string" || !field.trim() || field.trim().length > max)
      throw new Error(`${prefix}${key} needs 1–${max} characters.`);
  }
  check(draft, "title", 160);
  check(draft, "author", 120);
  check(draft, "category", 60);
  check(draft, "rights_reference", 1000);
  if (draft.editorial_notes) check(draft, "editorial_notes", 2000);
  scenes.forEach((scene, i) => {
    const prefix = `Scene ${i + 1} · `;
    check(record(scene), "chapter", 50, prefix);
    check(record(scene), "narration", 4000, prefix);
    check(record(scene), "visual_prompt", 600, prefix);
  });
  if (draft.preset === "kids_story" && !kids) throw new Error("Enable Made for Kids in Channel settings first.");
  const entry = authoredQueueEntry(draft, "preview", kids);
  if (!entry) throw new Error("Check preset, scene details and optional fields against the example. Explainers require reference and excerpt.");
  return { draft, title: entry.title, count: scenes.length };
}
