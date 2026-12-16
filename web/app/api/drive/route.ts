import { createHash } from "node:crypto";
import { NextRequest, NextResponse } from "next/server";
import { apiError, requireUser } from "@/lib/api-auth";
import { ensureFolder, findFolder, folioCaseRoot, getJson, getNamedJson, listFiles, putFile } from "@/lib/drive";
import { dispatchWorkflow, githubFetch, repositoryPath } from "@/lib/github";
import { savedSceneBeats, type Scene } from "@/lib/scene-repair";

export const runtime = "nodejs";
export const maxDuration = 30;

function sceneEditRevision(scenes: unknown) {
  const fields = Array.isArray(scenes)
    ? scenes.map((scene) => [scene?.scene_id, scene?.narration, scene?.visual_prompt, scene?.beats]) : [];
  return createHash("sha256").update(JSON.stringify(fields)).digest("hex");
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
      return NextResponse.json({
        folder: episodeFolders.find((folder) => folder.id === id),
        files: contents,
        episode,
        review,
        advisory,
        progress,
        episodeFileId: episodeFile.id,
        editRevision: sceneEditRevision((episode as { script?: { scenes?: unknown } })?.script?.scenes),
      });
    }
    if (action === "queue") {
      const [books, lessons] = await Promise.all([
        getNamedJson(state, "books.json"),
        getNamedJson(state, "editorial_lessons.json"),
      ]);
      return NextResponse.json({ books: books?.data ?? null, queueRevision: books ? queueRevision(books.data) : null, lessons: lessons?.data ?? null });
    }
    if (action === "assets") {
      const bgm = await findFolder("bgm_library", state);
      const sfx = await findFolder("sfx_library", state);
      const library = await githubFetch(`/repos/${repositoryPath()}/contents/src/youtube_audio_library.json`) as { content?: string };
      if (!library.content) throw new Error("Unable to read the audio library from GitHub");
      const catalog = JSON.parse(Buffer.from(library.content, "base64").toString("utf8"));
      const expectedBgm = new Set<string>();
      for (const categories of Object.values(catalog) as Array<Record<string, Array<{ track: string; artist: string }>>>) {
        for (const tracks of Object.values(categories)) {
          for (const item of tracks) expectedBgm.add(`${item.track} - ${item.artist}.mp3`);
        }
      }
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
    if (action === "saveEpisode" || action === "approveEpisode" || action === "refreshScene" || action === "requestAdvisoryReview") {
      const id = body.id;
      if (typeof id !== "string" || !buffer || !(await listFiles(buffer, true)).some((folder) => folder.id === id)) {
        return NextResponse.json({ error: "Episode not found" }, { status: 404 });
      }
      if (action === "requestAdvisoryReview") {
        const saved = await getNamedJson(id, "episode.json");
        const episodeId = saved?.data?.episode_id;
        if (typeof episodeId !== "string" || !/^ep_[A-Za-z0-9_-]+_p[1-9]\d*$/.test(episodeId) ||
            saved?.data?.generation_mode === "trial") {
          return NextResponse.json({ error: "Choose a saved production episode." }, { status: 400 });
        }
        await dispatchWorkflow("m1_write_buffer.yml", { review_episode: episodeId });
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
        if (body.editRevision !== undefined && body.editRevision !== sceneEditRevision(scenes)) {
          return NextResponse.json({ error: "This script changed in Drive since it was opened. Copy any unsaved edits before reloading." }, { status: 409 });
        }
        const edits = edited as Scene[];
        const updatedScenes = (scenes as Scene[]).map((scene, index) => ({
          ...scene,
          narration: edits[index].narration,
          visual_prompt: edits[index].visual_prompt,
          beats: savedSceneBeats(scene, edits[index]),
        }));
        const changed = (scenes as Scene[]).some((scene, index) => {
          const next = updatedScenes[index];
          return scene.narration !== next.narration || scene.visual_prompt !== next.visual_prompt ||
            JSON.stringify(scene.beats) !== JSON.stringify(next.beats);
        });
        const updated = {
          ...stored.data,
          editorial_review: {
            ...stored.data.editorial_review,
            script_sha256: changed ? null : stored.data.editorial_review?.script_sha256,
          },
          script: {
            ...stored.data.script,
            scenes: updatedScenes,
          },
        };
        await putFile(id, "episode.json", JSON.stringify(updated, null, 2), "application/json");
        return NextResponse.json({ ok: true });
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
    if (action === "saveLessons") {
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
