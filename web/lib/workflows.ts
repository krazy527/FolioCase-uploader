export const workflows = {
  "m1_write_buffer.yml": {
    label: "M1 · Write buffer",
    inputs: {
      mode: ["prod", "trial"],
      episode: "text",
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
      mode: ["prod", "preview", "trial"],
      episode: "text",
      takelab_retry_shot: "text",
      takelab_retry_scene: "text",
      takelab_recover_held: "text",
      takelab_correction: "text",
      takelab_pilot: ["off", "batch", "wan_flf"],
      background_music: "text",
      trial_episode: "text",
      trial_scene: "text",
      trial_takelab: "boolean",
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
  "queue_migration.yml": { label: "Queue · Move content out of books.json", inputs: { mode: ["check", "move"] } },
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

export const episodeIdPattern = /^ep_[A-Za-z0-9_-]+_p[1-9]\d*$/;

export function workflowInputIssue(workflow: keyof typeof workflows, inputs: Record<string, string | boolean>) {
  const trial = inputs.mode === "trial";
  if (workflow === "m1_write_buffer.yml") {
    const targetAsset = inputs.refresh_asset && inputs.refresh_asset !== "all";
    const refresh = inputs.refresh_episode || inputs.refresh_scene || targetAsset;
    const check = inputs.cloudflare_check && inputs.cloudflare_check !== "off";
    if (inputs.episode && !episodeIdPattern.test(String(inputs.episode))) return "Choose a valid pending episode.";
    if (inputs.trial_episode && !trial) return "Choose trial mode to draft a trial episode.";
    if ([trial, !!inputs.episode, !!inputs.review_episode, !!refresh, !!check, !!inputs.selection_only].filter(Boolean).length > 1) {
      return "Choose one M1 action: selected draft, trial, saved review, refresh, Cloudflare check, or selection only.";
    }
    if ((inputs.refresh_scene || targetAsset) && !inputs.refresh_episode) return "A targeted refresh requires an episode ID.";
    if (inputs.refresh_scene && targetAsset) return "Choose either one scene or one thumbnail/Short asset.";
    if (inputs.refresh_scene && !/^[1-9]\d*$/.test(String(inputs.refresh_scene))) return "Enter a positive scene number.";
  }
  if (workflow === "m2_render_upload.yml") {
    if (inputs.takelab_pilot && inputs.takelab_pilot !== "off" &&
        (inputs.mode !== "preview" || !inputs.episode || inputs.takelab_recover_held ||
          inputs.takelab_retry_scene || inputs.takelab_retry_shot || inputs.takelab_correction)) {
      return "Choose Drive Preview and a buffered episode for the TakeLab pilot. Clear the recovery inputs.";
    }
    if (inputs.takelab_recover_held) {
      if (inputs.mode !== "preview" || !inputs.episode || inputs.takelab_retry_scene ||
          inputs.takelab_retry_shot || inputs.takelab_correction ||
          !/^(all|follow-up|([1-9]\d*|short)(,[ \t]*([1-9]\d*|short))*)$/.test(String(inputs.takelab_recover_held))) {
        return "Choose Drive Preview and an episode. Use all, follow-up, or scene numbers such as 1,3,short for bulk recovery.";
      }
    }
    if (inputs.takelab_retry_shot || inputs.takelab_correction || inputs.takelab_retry_scene) {
      if (inputs.mode !== "preview" || !inputs.episode || !/^shot-\d{3,}$/.test(String(inputs.takelab_retry_shot))) {
        return "Choose Drive Preview, a buffered episode and a held shot such as shot-005.";
      }
      if (inputs.takelab_retry_scene && !/^([1-9]\d*|short)$/.test(String(inputs.takelab_retry_scene))) {
        return "Enter one Long scene number or short for the held shot.";
      }
      if (String(inputs.takelab_correction || "").length > 400) return "Keep the correction within 400 characters.";
    }
    if (inputs.trial_takelab === true && (!trial || !episodeIdPattern.test(String(inputs.trial_episode)) ||
        !/^[1-9]\d*$/.test(String(inputs.trial_scene)))) {
      return "Choose Private Trial, a saved episode and one scene for TakeLab export.";
    }
    if (inputs.episode && !episodeIdPattern.test(String(inputs.episode))) return "Choose a valid buffered episode.";
    if (inputs.episode && (trial || inputs.hf_voice_only_episode || inputs.retry_captions_episode)) {
      return "Use the episode target for Production, Drive Preview or saved preview approval.";
    }
    if (inputs.mode === "preview" && (inputs.approve_preview || inputs.hf_voice_only_episode || inputs.retry_captions_episode)) {
      return "Choose Drive Preview separately from release, voice-only and caption repair.";
    }
    if (inputs.background_music) {
      const choice = String(inputs.background_music).trim();
      const mp3 = choice.length <= 200 && /\.mp3$/i.test(choice) && !/[\\/\x00-\x1f\x7f]/.test(choice);
      if (!["auto", "horror_piano"].includes(choice) && !/^file:[\w-]{10,200}$/.test(choice) && !mp3) {
        return "Choose a Drive library MP3, Horror piano, or Automatic.";
      }
      if ((!trial && !inputs.episode) || inputs.approve_preview || inputs.hf_voice_only_episode || inputs.retry_captions_episode ||
          ["meera", "meera-grounded"].includes(String(inputs.trial_episode))) {
        return "Background music applies to a selected Production or Drive Preview episode, or a private episode trial.";
      }
    }
    const trialArt = inputs.trial_art && inputs.trial_art !== "reuse";
    if (!trial && (inputs.trial_episode || inputs.trial_scene || trialArt)) return "Choose trial mode for trial episode, scene or artwork inputs.";
    if ([trial, !!inputs.hf_voice_only_episode, !!inputs.approve_preview, !!inputs.retry_captions_episode].filter(Boolean).length > 1) {
      return "Choose one M2 action: trial, HF voice only, preview approval, or caption retry.";
    }
    if (["meera", "meera-grounded"].includes(String(inputs.trial_episode)) && (inputs.trial_scene || trialArt)) {
      return "Meera auditions use their own scenes and artwork. Clear the trial scene and leave artwork on reuse.";
    }
  }
  return "";
}
