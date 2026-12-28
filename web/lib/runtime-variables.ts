/**
 * GitHub Actions repository variables the portal manages. When a variable has choices, the first one is what the
 * pipeline uses while the variable is unset, so the settings page can show it as the current value.
 */
import { elevenLabsModels } from "@/lib/elevenlabs-model";

/** The largest FOLIOCASE_MOTION_SHARDS value the pipeline accepts (MAX_SHARDS in pipeline/motion_jobs.py). */
export const maxMotionShards = 16;

type RuntimeVariable = { help: string; choices?: readonly string[] };

export const runtimeVariables = {
  FOLIOCASE_REVIEW_REQUIRED: { help: "Require a rendered preview before production release", choices: ["false", "true"] },
  FOLIOCASE_REVIEW_ON_VOICE_FALLBACK: { help: "Require approval when the chosen voice changes", choices: ["false", "true"] },
  FOLIOCASE_NARRATOR_AVATAR: { help: "Default narrator avatar mode" },
  FOLIOCASE_ELEVENLABS_MODEL: { help: "Default ElevenLabs synthesis model", choices: elevenLabsModels },
  FOLIOCASE_ELEVENLABS_NONCOMMERCIAL: { help: "Allow the unfunded ElevenLabs key for non-commercial use", choices: ["false", "true"] },
  ELEVENLABS_VOICE_ID: { help: "Default ElevenLabs voice ID" },
  ELEVENLABS_VOICE_IDS: { help: "Optional voice ID map used by narrator selection" },
  FOLIOCASE_TAKELAB_DAILY: { help: "Enable Video (TakeLab) animated episodes on the hosted Modal GPU", choices: ["false", "true"] },
  TAKELAB_DAILY_MOTION_TIER: {
    help: "Animation quality: narration_fast (512 × 288) or narration_detail (832 × 480, more GPU time)",
    choices: ["narration_fast", "narration_detail"],
  },
  FOLIOCASE_WORK_AHEAD: {
    help: "On days without a posting slot, use the free daily allowances to prepare the next Video episode",
    choices: ["true", "false"],
  },
  FOLIOCASE_MOTION_SHARDS: {
    help: "Parallel jobs that render 2.5D clips for a long episode (0 renders them in the render job)",
    choices: ["8", ...Array.from({ length: maxMotionShards + 1 }, (_, count) => String(count)).filter((count) => count !== "8")],
  },
} satisfies Record<string, RuntimeVariable>;

export type RuntimeVariableName = keyof typeof runtimeVariables;
export const runtimeVariableNames = Object.keys(runtimeVariables) as RuntimeVariableName[];

export function runtimeVariable(name: string): RuntimeVariable | undefined {
  return Object.hasOwn(runtimeVariables, name) ? runtimeVariables[name as RuntimeVariableName] : undefined;
}
