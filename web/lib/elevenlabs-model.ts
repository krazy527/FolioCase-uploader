export const elevenLabsModels = ["auto", "eleven_v3", "eleven_multilingual_v2", "eleven_flash_v2_5"] as const;

export function cleanElevenLabsModel(value: string) {
  return value.replace(/[\u200b\u200c\u200d\u2060\ufeff]/g, "").trim() || "auto";
}
