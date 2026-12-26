import { createHash } from "node:crypto";
import { NextRequest, NextResponse } from "next/server";
import { apiError, requireUser } from "@/lib/api-auth";
import { expectedMusicFiles } from "@/lib/audio-library";
import { ensureFolder, findFolder, folioCaseRoot, getJson, getNamedJson, listFiles, putFile } from "@/lib/drive";
import { dispatchWorkflow } from "@/lib/github";
import { savedSceneBeats, type Scene } from "@/lib/scene-repair";
import { validDirections, validPronunciations, withStoryHolds } from "@/lib/production-plan";
import { approveLesson } from "@/lib/lesson-approval";
import { readPresets } from "@/lib/creative-presets";
import { sameOrigin } from "@/lib/request-origin";
import { castDecision, castDecisionFile } from "@/lib/cast-approval";
import { runEstimate } from "@/lib/run-estimate";
import { shotPlanFile, updateShotLocks } from "@/lib/shot-locks";
import { historyFolder, historyLimit, historyName, historyPattern, historySnapshot } from "@/lib/episode-history";
import {
  storyDecision, storyDecisionFile, storyEditNeedsReview, storyRecheckNeeded, updateClueLine,
} from "@/lib/story-approval";
import { updateVideoStyle } from "@/lib/video-style";

export const runtime = "nodejs";
export const maxDuration = 30;

function sceneEditRevision(scenes: unknown, plan?: unknown) {
  const fields = Array.isArray(scenes)
    ? scenes.map((scene) => [scene?.scene_id, scene?.narration, scene?.visual_prompt, scene?.beats,
      ...(scene?.pronunciations ? [scene.pronunciations] : [])]) : [];
  return createHash("sha256").update(JSON.stringify(plan ? [fields, plan] : fields)).digest("hex");
}

function queueRevision(books: unknown) {
  return createHash("sha256").update(JSON.stringify(books)).digest("hex");
}

async function folders() {
  const root = await folioCaseRoot();
  const buffer = await findFolder("buffer", root);
  const state = await findFolder("state", root);
  if (!state?.id) throw new Error("FolioCase/state folder was not found");
  return { root, buffer: buffer?.id, state: state.id };
}

export async function GET(request: NextRequest) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    const action = request.nextUrl.searchParams.get("action");
    const { buffer, state } = await folders();
    if (action === "buffer") {
      return NextResponse.json({ episodes: buffer ? await listFiles(buffer, true) : [] });
    }
    if (action === "episode") {
      const id = request.nextUrl.searchParams.get("id");
      if (!id || !buffer) return NextResponse.json({ error: "Episode is required" }, { status: 400 });
      const episodeFolders = await listFiles(buffer, true);
      if (!episodeFolders.some((folder) => folder.id === id)) return NextResponse.json({ error: "Episode not found" }, { status: 404 });
      const contents = await listFiles(id, false);
      const find = (name: string) => contents.find((file) => file.name === name);
      const episodeFile = find("episode.json");
      if (!episodeFile) return NextResponse.json({ error: "episode.json not found" }, { status: 404 });
      const [episode, review, advisory, progress] = await Promise.all([
        getJson(episodeFile.id),
        find("editorial_review.json") ? getJson(find("editorial_review.json")!.id) : Promise.resolve(null),
        find("editorial_suggestions.json") ? getJson(find("editorial_suggestions.json")!.id) : Promise.resolve(null),
        find("script_progress.json") ? getJson(find("script_progress.json")!.id) : Promise.resolve(null),
      ]);
      const castFolder = (episode as { cast_review?: unknown })?.cast_review ? await findFolder("character_references", id) : undefined;
      const castFiles = castFolder ? Object.fromEntries((await listFiles(castFolder.id, false)).map((file) => [file.name, file.id])) : undefined;
      return NextResponse.json({
        folder: episodeFolders.find((folder) => folder.id === id),
        files: contents,
        ...(castFiles ? { castFiles } : {}),
        episode,
        review,
        advisory,
        progress,
        episodeFileId: episodeFile.id,
        editRevision: sceneEditRevision((episode as { script?: { scenes?: unknown } })?.script?.scenes,
          (episode as { production_plan?: unknown })?.production_plan),
      });
    }
    if (action === "estimate") {
      const id = request.nextUrl.searchParams.get("id");
      if (!id || !buffer || !(await listFiles(buffer, true)).some((folder) => folder.id === id)) {
        return NextResponse.json({ error: "Episode not found" }, { status: 404 });
      }
      const [files, brand] = await Promise.all([listFiles(id, false), getNamedJson(state, "brand.json")]);
      const episodeFile = files.find((file) => file.name === "episode.json");
      if (!episodeFile) return NextResponse.json({ error: "episode.json not found" }, { status: 404 });
      const reserve = Number(request.nextUrl.searchParams.get("reserve") || 0);
      return NextResponse.json({ estimate: runEstimate(await getJson(episodeFile.id), brand?.data, files.map((file) => file.name), reserve) });
    }
    if (action === "episodeHistory") {
      const id = request.nextUrl.searchParams.get("id");
      const version = request.nextUrl.searchParams.get("version");
      if (!id || !buffer || !(await listFiles(buffer, true)).some((folder) => folder.id === id)) {
        return NextResponse.json({ error: "Episode not found" }, { status: 404 });
      }
      const folder = await findFolder(historyFolder, id);
      const versions = folder ? (await listFiles(folder.id, false)).filter((file) => historyPattern.test(file.name))
        .sort((a, b) => b.name.localeCompare(a.name)).slice(0, historyLimit) : [];
      if (!version) return NextResponse.json({ versions: versions.map(({ id: fileId, name }) => ({ id: fileId, name })) });
      const chosen = versions.find((file) => file.id === version);
      if (!chosen) return NextResponse.json({ error: "Version not found" }, { status: 404 });
      return NextResponse.json({ snapshot: await getJson(chosen.id) });
    }
    if (action === "queue") {
      const [books, lessons, observations] = await Promise.all([
        getNamedJson(state, "books.json"),
        getNamedJson(state, "editorial_lessons.json"),
        getNamedJson(state, "editorial_observations.json").catch(() => null),
      ]);
      return NextResponse.json({ books: books?.data ?? null, queueRevision: books ? queueRevision(books.data) : null,
        lessons: lessons?.data ?? null, lessonsRevision: queueRevision(lessons?.data ?? null),
        promotionReview: observations?.data?.promotion_review ?? null });
    }
    if (action === "assets") {
      const bgm = await findFolder("bgm_library", state);
      const sfx = await findFolder("sfx_library", state);
      const expectedBgm = await expectedMusicFiles();
      return NextResponse.json({
        bgm: bgm?.id ? await listFiles(bgm.id, false) : [],
        sfx: sfx?.id ? await listFiles(sfx.id, false) : [],
        expectedBgm: [...expectedBgm],
      });
    }
    return NextResponse.json({ error: "Unknown Drive action" }, { status: 400 });
  } catch (error) {
    return apiError(error);
  }
}

export async function POST(request: NextRequest) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    const body = await request.json();
    const action = body.action as string;
    const { buffer, state } = await folders();
    if (action === "saveEpisode" || action === "approveEpisode" || action === "refreshScene" || action === "requestAdvisoryReview" || action === "requestEvidenceReview" ||
        action === "approveStory" || action === "approveCast" || action === "retakePortrait" || action === "setShotLocks" ||
        action === "setVideoStyle" || action === "recheckStory" || action === "setClueLine") {
      const id = body.id;
      if (typeof id !== "string" || !buffer || !(await listFiles(buffer, true)).some((folder) => folder.id === id)) {
        return NextResponse.json({ error: "Episode not found" }, { status: 404 });
      }
      if (action === "approveStory") {
        if (!sameOrigin(request) || !auth.session.user?.name) return NextResponse.json({ error: "Forbidden" }, { status: 403 });
        const saved = await getNamedJson(id, "episode.json");
        const result = storyDecision(saved?.data, body, auth.session.user.name);
        if (!result.decision) return NextResponse.json({ error: result.error }, { status: 409 });
        await putFile(id, storyDecisionFile, JSON.stringify(result.decision, null, 2), "application/json");
        return NextResponse.json({ ok: true });
      }
      if (action === "setShotLocks") {
        if (!sameOrigin(request) || !auth.session.user?.name) return NextResponse.json({ error: "Forbidden" }, { status: 403 });
        const stored = await getNamedJson(id, "episode.json");
        if (!stored) return NextResponse.json({ error: "episode.json not found" }, { status: 404 });
        const sceneIds = body.scene_ids === "all" ? "all" : Array.isArray(body.scene_ids) && body.scene_ids.every(Number.isSafeInteger)
          ? body.scene_ids as number[] : null;
        if (!sceneIds || typeof body.locked !== "boolean") return NextResponse.json({ error: "Choose scenes and lock or unlock." }, { status: 400 });
        const plan = body.locked ? await getNamedJson(id, shotPlanFile) : null;
        const result = updateShotLocks(stored.data, plan?.data, sceneIds, body.locked, auth.session.user.name);
        if (!result.locks) return NextResponse.json({ error: result.error }, { status: 409 });
        await putFile(id, "episode.json", JSON.stringify({ ...stored.data, shot_locks: result.locks }, null, 2), "application/json", stored.id);
        return NextResponse.json({ ok: true, locked: Object.keys(result.locks).length });
      }
      if (action === "setVideoStyle") {
        if (!sameOrigin(request) || !auth.session.user?.name) return NextResponse.json({ error: "Forbidden" }, { status: 403 });
        const stored = await getNamedJson(id, "episode.json");
        if (!stored) return NextResponse.json({ error: "episode.json not found" }, { status: 404 });
        const result = updateVideoStyle(stored.data, body.style);
        if (!result.episode) return NextResponse.json({ error: result.error }, { status: 409 });
        await putFile(id, "episode.json", JSON.stringify(result.episode, null, 2), "application/json", stored.id);
        return NextResponse.json({ ok: true, style: result.episode.video_style });
      }
      if (action === "approveCast" || action === "retakePortrait") {
        if (!sameOrigin(request) || !auth.session.user?.name) return NextResponse.json({ error: "Forbidden" }, { status: 403 });
        const saved = await getNamedJson(id, "episode.json");
        const result = castDecision(saved?.data, body, auth.session.user.name);
        if (!result.decision) return NextResponse.json({ error: result.error }, { status: 409 });
        await putFile(id, castDecisionFile, JSON.stringify(result.decision, null, 2), "application/json");
        return NextResponse.json({ ok: true });
      }
      if (action === "setClueLine") {
        if (!sameOrigin(request) || !auth.session.user?.name) return NextResponse.json({ error: "Forbidden" }, { status: 403 });
        const stored = await getNamedJson(id, "episode.json");
        if (!stored) return NextResponse.json({ error: "episode.json not found" }, { status: 404 });
        const result = updateClueLine(stored.data, body.clue_id, body.evidence);
        if (!result.episode) return NextResponse.json({ error: result.error }, { status: 409 });
        // Keep the version being replaced, so the editor can compare or restore it from Buffer → History.
        const history = await ensureFolder(historyFolder, id);
        await putFile(history, historyName(new Date()), JSON.stringify(historySnapshot(stored.data), null, 2), "application/json");
        await putFile(id, "episode.json", JSON.stringify(result.episode, null, 2), "application/json", stored.id);
        return NextResponse.json({ ok: true });
      }
      if (action === "recheckStory") {
        if (!sameOrigin(request) || !auth.session.user?.name) return NextResponse.json({ error: "Forbidden" }, { status: 403 });
        const saved = await getNamedJson(id, "episode.json");
        const episodeId = saved?.data?.episode_id;
        if (typeof episodeId !== "string" || !/^ep_[A-Za-z0-9_-]+_p[1-9]\d*$/.test(episodeId) ||
            saved?.data?.generation_mode === "trial") {
          return NextResponse.json({ error: "Choose a saved production episode." }, { status: 400 });
        }
        if (!storyRecheckNeeded(saved?.data)) {
          return NextResponse.json({ error: "Only a story edited since its review can be re-checked. Save the scene edits first." }, { status: 409 });
        }
        // M1 reviews the edited story for this episode and stops at the story gate; nothing paid runs before approval.
        await dispatchWorkflow("m1_write_buffer.yml", { episode: episodeId });
        return NextResponse.json({ ok: true }, { status: 202 });
      }
      if (action === "requestAdvisoryReview" || action === "requestEvidenceReview") {
        const saved = await getNamedJson(id, "episode.json");
        const episodeId = saved?.data?.episode_id;
        if (typeof episodeId !== "string" || !/^ep_[A-Za-z0-9_-]+_p[1-9]\d*$/.test(episodeId) ||
            saved?.data?.generation_mode === "trial") {
          return NextResponse.json({ error: "Choose a saved production episode." }, { status: 400 });
        }
        if (action === "requestEvidenceReview" && (saved?.data?.editorial_review?.claim_hold !== true ||
            !["buffered", "awaiting_visuals"].includes(saved?.data?.status) || saved?.data?.youtube_upload?.youtube_video_id ||
            saved?.data?.youtube_upload?.approved_preview_sha256)) {
          return NextResponse.json({ error: "Choose an unreleased draft with an evidence hold." }, { status: 409 });
        }
        await dispatchWorkflow("m1_write_buffer.yml", { review_episode: episodeId,
          ...(action === "requestEvidenceReview" ? { editorial_review: "report" } : {}) });
        return NextResponse.json({ ok: true }, { status: 202 });
      }
      if (action === "saveEpisode") {
        if (!body.episode || typeof body.episode !== "object" || !Array.isArray(body.episode.script?.scenes)) {
          return NextResponse.json({ error: "Invalid episode payload" }, { status: 400 });
        }
        const stored = await getNamedJson(id, "episode.json");
        if (!stored) return NextResponse.json({ error: "episode.json not found" }, { status: 404 });
        if (stored.data?.youtube_upload?.youtube_video_id || stored.data?.youtube_upload?.approved_preview_sha256) {
          return NextResponse.json({ error: "This script is tied to an approved or uploaded release." }, { status: 409 });
        }
        const scenes = stored.data?.script?.scenes;
        const edited = body.episode.script.scenes;
        if (!Array.isArray(scenes) || !Array.isArray(edited) || edited.length !== scenes.length) {
          return NextResponse.json({ error: "Scene edits are invalid or no longer match the saved episode." }, { status: 409 });
        }
        const invalidEdit = (edited as unknown[]).some((candidate, index) => {
          if (!candidate || typeof candidate !== "object" || Array.isArray(candidate)) return true;
          const scene = candidate as Record<string, unknown>;
          return scene.scene_id !== scenes[index].scene_id ||
            typeof scene.narration !== "string" || scene.narration.length > 10_000 ||
            typeof scene.visual_prompt !== "string" || scene.visual_prompt.length > 5_000;
        });
        if (invalidEdit) {
          return NextResponse.json({ error: "Scene edits are invalid or no longer match the saved episode." }, { status: 409 });
        }
        const plan = stored.data.production_plan;
        if ((plan || body.editRevision !== undefined) && body.editRevision !== sceneEditRevision(scenes, plan)) {
          return NextResponse.json({ error: "This script changed in Drive since it was opened. Copy any unsaved edits before reloading." }, { status: 409 });
        }
        const edits = edited as Scene[];
        let nextPlan = plan;
        if (plan) {
          if (plan.schema_version !== 1 || plan.input_kind !== "authored" || !Number.isSafeInteger(plan.revision)
              || plan.revision < 1 || edits.some((scene, i) => scene.narration !== scenes[i].narration)) {
            return NextResponse.json({ error: "The production plan locks this narration. Reload the saved script." }, { status: 409 });
          }
          const directions = body.episode.production_plan?.directions;
          if (!validDirections(directions, scenes)) {
            return NextResponse.json({ error: "Check sound choices, word occurrences and timing." }, { status: 400 });
          }
          if (edits.some((scene) => !validPronunciations(scene.pronunciations ?? [], scene.narration || ""))) {
            return NextResponse.json({ error: "Select an existing word and supply one pronunciation." }, { status: 400 });
          }
          if (JSON.stringify(plan.directions) !== JSON.stringify(directions) || edits.some((scene, i) =>
            JSON.stringify(scene.pronunciations ?? []) !== JSON.stringify(scenes[i].pronunciations ?? []))) {
            nextPlan = { ...plan, directions, revision: plan.revision + 1 };
          }
        }
        const updatedScenes = (scenes as Scene[]).map((scene, index) => ({
          // Story sounds: keep each scene's narrator holds in step with the edited cues.
          ...(nextPlan ? withStoryHolds(scene, nextPlan.directions[index]) : scene),
          narration: edits[index].narration,
          visual_prompt: edits[index].visual_prompt,
          beats: plan ? scene.beats : savedSceneBeats(scene, edits[index]),
          ...(plan ? { pronunciations: edits[index].pronunciations?.length ? edits[index].pronunciations : undefined } : {}),
        }));
        const changed = (scenes as Scene[]).some((scene, index) => {
          const next = updatedScenes[index];
          return scene.narration !== next.narration || scene.visual_prompt !== next.visual_prompt ||
            JSON.stringify(scene.beats) !== JSON.stringify(next.beats);
        });
        // A story's review covers its exact narration: an edit sends it back to M1 for a new review.
        const storyRecheck = storyEditNeedsReview(stored.data, (scenes as Scene[]).map((scene) => scene.narration),
          updatedScenes.map((scene) => scene.narration));
        const updated = {
          ...stored.data,
          ...(plan ? { production_plan: nextPlan } : {}),
          ...(changed ? { editorial_review: { ...stored.data.editorial_review, script_sha256: null } } : {}),
          ...(storyRecheck ? { story_review_outdated: true } : {}),
          script: {
            ...stored.data.script,
            scenes: updatedScenes,
          },
        };
        if (changed || nextPlan !== plan) {
          updated.creator_edit_id = createHash("sha256").update(JSON.stringify([
            updated.script.scenes, nextPlan, stored.data.creator_edit_id,
          ])).digest("hex");
          // Keep the version being replaced, so the editor can compare or restore it from Buffer → History.
          const history = await ensureFolder(historyFolder, id);
          await putFile(history, historyName(new Date()), JSON.stringify(historySnapshot(stored.data), null, 2), "application/json");
          await putFile(id, "episode.json", JSON.stringify(updated, null, 2), "application/json", stored.id);
        }
        if (plan) {
          try {
            await putFile(id, "production_plan.json", JSON.stringify(nextPlan, null, 2), "application/json");
          } catch {
            return NextResponse.json({ ok: true, warning: "The active episode is saved. Save again to sync the separate production plan copy." });
          }
        }
        return NextResponse.json({ ok: true, ...(storyRecheck ? { storyRecheck: true } : {}) });
      }
      if (action === "approveEpisode") {
        const [packageData, review] = await Promise.all([
          getNamedJson(id, "episode.json"),
          getNamedJson(id, "editorial_review.json"),
        ]);
        const checkpointHash = packageData?.data?.editorial_review?.script_sha256;
        const reportHash = review?.data?.final_sha256;
        if (packageData?.data?.editorial_review?.claim_hold === true) {
          return NextResponse.json({ error: "Resolve the evidence findings or rerun a pending review before this episode can continue." }, { status: 409 });
        }
        if (packageData?.data?.status !== "awaiting_visuals" || packageData?.data?.editorial_review?.status !== "held" ||
            typeof checkpointHash !== "string" || checkpointHash !== reportHash) {
          return NextResponse.json({ error: "Review fingerprint is missing or does not match the held script; approval was not written." }, { status: 409 });
        }
        await putFile(id, "editorial_decision.json", JSON.stringify({
          approved: true,
          script_sha256: checkpointHash,
          approved_at: new Date().toISOString(),
          approved_by: process.env.ALLOWED_GITHUB_USER || "krazy527",
        }, null, 2), "application/json");
        return NextResponse.json({ ok: true });
      }
      const scene = String(body.scene ?? "");
      const saved = await getNamedJson(id, "episode.json");
      const available = saved?.data?.script?.scenes;
      if (!/^\d+$/.test(scene) || !Array.isArray(available) ||
          !available.some((item: Record<string, unknown>) => item.scene_id === Number(scene))) {
        return NextResponse.json({ error: "Choose a scene from the saved episode." }, { status: 400 });
      }
      await dispatchWorkflow("m1_write_buffer.yml", { refresh_episode: String(saved?.data?.episode_id || ""), refresh_scene: scene });
      return NextResponse.json({ ok: true }, { status: 202 });
    }
    if (action === "saveQueue") {
      if (!body.books || typeof body.books !== "object" || !Array.isArray(body.books.queue) ||
          body.books.queue.length > 500 || body.books.queue.some((book: Record<string, unknown>) =>
            typeof book.id !== "string" || typeof book.title !== "string" || typeof book.author !== "string" ||
            !["pending", "skipped", "buffered", "published"].includes(String(book.status)))) {
        return NextResponse.json({ error: "Invalid books data" }, { status: 400 });
      }
      if (new Set(body.books.queue.map((book: { id: string }) => book.id)).size !== body.books.queue.length) {
        return NextResponse.json({ error: "Book IDs must be unique" }, { status: 400 });
      }
      const stored = await getNamedJson(state, "books.json");
      if (body.queueRevision !== undefined && (!stored || body.queueRevision !== queueRevision(stored.data))) {
        return NextResponse.json({ error: "The queue changed in Drive. Reload before saving." }, { status: 409 });
      }
      await putFile(state, "books.json", JSON.stringify({ ...stored?.data, ...body.books }, null, 2), "application/json", stored?.id);
      return NextResponse.json({ ok: true });
    }
    if (action === "approveLesson" || action === "revokeLesson") {
      if (!sameOrigin(request) || !auth.session.user?.name) return NextResponse.json({ error: "Forbidden" }, { status: 403 });
      const stored = await getNamedJson(state, "editorial_lessons.json");
      const lessons = stored?.data ?? { version: 1, rules: [] };
      if (!Array.isArray(lessons.rules) || body.revision !== queueRevision(stored?.data ?? null)) {
        return NextResponse.json({ error: "Check the saved lesson format or reload the current revision." }, { status: 409 });
      }
      const rules = [...lessons.rules];
      if (action === "approveLesson") {
        const ids = String(body.rule?.format).startsWith("preset_")
          ? (await readPresets(state)).presets.map((row) => row.id) : [];
        const rule = approveLesson(body.rule, auth.session.user.name, ids);
        if (!rule || rules.some((item) => item?.id === rule.id)) {
          return NextResponse.json({ error: "Check the lesson, scope and evidence episode IDs." }, { status: 400 });
        }
        rules.push(rule);
      } else {
        const index = rules.findIndex((item) => item?.id === body.id && item.format && item.approval);
        if (index < 0) return NextResponse.json({ error: "No active scoped lesson found." }, { status: 404 });
        rules[index] = { ...rules[index], approval: null };
      }
      const payload = JSON.stringify({ ...lessons, rules }, null, 2);
      if (payload.length > 1_000_000) return NextResponse.json({ error: "Lessons data exceeds 1 MB" }, { status: 413 });
      await putFile(state, "editorial_lessons.json", payload, "application/json", stored?.id);
      return NextResponse.json({ ok: true });
    }
    if (action === "saveLessons") {
      if (body.revision !== undefined) {
        const stored = await getNamedJson(state, "editorial_lessons.json");
        if (body.revision !== queueRevision(stored?.data ?? null)) {
          return NextResponse.json({ error: "Lessons changed. Reload before saving." }, { status: 409 });
        }
      }
      const serialized = JSON.stringify(body.lessons ?? [], null, 2);
      if (serialized.length > 1_000_000) return NextResponse.json({ error: "Lessons data exceeds 1 MB" }, { status: 413 });
      await putFile(state, "editorial_lessons.json", serialized, "application/json");
      return NextResponse.json({ ok: true });
    }
    if (action === "uploadAsset") {
      const { name, kind, mimeType, base64 } = body;
      if (!["bgm", "sfx"].includes(kind) || typeof name !== "string" || name.length > 200 || /[\\/]/.test(name) ||
          typeof base64 !== "string" || base64.length > 4_300_000) {
        return NextResponse.json({ error: "Invalid upload" }, { status: 400 });
      }
      const allowedMime = kind === "bgm" ? ["audio/mpeg"] : ["audio/wav", "audio/mpeg", "audio/x-wav"];
      if (!allowedMime.includes(mimeType)) return NextResponse.json({ error: "Unsupported audio type" }, { status: 400 });
      const extension = name.toLowerCase().split(".").pop();
      if ((kind === "bgm" && extension !== "mp3") || (kind === "sfx" && !["mp3", "wav"].includes(extension || ""))) {
        return NextResponse.json({ error: "File extension does not match upload type" }, { status: 400 });
      }
      const bytes = Buffer.from(base64, "base64");
      if (bytes.length > 3 * 1024 * 1024 || bytes.length === 0) return NextResponse.json({ error: "File must be between 1 byte and 3 MB" }, { status: 400 });
      const digest = createHash("sha256").update(bytes).digest("hex");
      const target = await findFolder(kind === "bgm" ? "bgm_library" : "sfx_library", state);
      const parentId = target?.id || await ensureFolder(kind === "bgm" ? "bgm_library" : "sfx_library", state);
      await putFile(parentId, name, bytes, mimeType);
      return NextResponse.json({ ok: true, digest });
    }
    return NextResponse.json({ error: "Unknown Drive action" }, { status: 400 });
  } catch (error) {
    return apiError(error);
  }
}
