export const workflows = {
  "m1_write_buffer.yml": {
    label: "M1 · Write buffer",
    inputs: {
      mode: ["prod", "trial"],
      trial_episode: "text",
      review_episode: "text",
      refresh_episode: "text",
      refresh_scene: "text",
      refresh_asset: ["all", "thumbnail", "short_1", "short_2", "short_3"],
      cloudflare_check: ["off", "access", "samples"],
      editorial_review: ["report", "revise", "enforce"],
      selection_only: "boolean",
    },
  },
  "m2_render_upload.yml": {
    label: "M2 · Render & upload",
    inputs: {
      mode: ["prod", "trial"],
      trial_episode: "text",
      trial_scene: "text",
      trial_art: ["reuse", "klein", "schnell", "dev", "cards"],
      voice_provider: ["auto", "edge-tts", "hf-parallel", "hf-indic-parler"],
      narrator_avatar: ["auto", "male", "female", "off"],
      hf_voice_only_episode: "text",
      approve_preview: "text",
      retry_captions_episode: "text",
    },
  },
  "m3_autonomous_loop.yml": { label: "M3 · Analytics & queue", inputs: {} },
  "m0_init.yml": { label: "M0 · Initialize Drive", inputs: {} },
  "editorial_pilots.yml": {
    label: "Editorial pilots",
    inputs: {
      action: ["draft", "preview", "compare"],
      pilot: ["book_idea", "original_mystery"],
      pilot_video_id: "text",
      baseline_video_id: "text",
      observation: "text",
      decision: ["none", "repeat", "revise", "retire"],
    },
  },
  "narrator_preview.yml": {
    label: "Narrator preview",
    inputs: {
      audio_file_id: "text",
      avatar: ["both", "male", "female"],
      side: ["right", "left"],
    },
  },
} as const;
