import { NextRequest, NextResponse } from "next/server";
import { apiError, requireUser } from "@/lib/api-auth";
import { record } from "@/lib/channel-profile";
import { channelFolders } from "@/lib/channel-store";
import { findFolder, getNamedJson, listFiles } from "@/lib/drive";
import { driveIdPattern, episodeDetail } from "@/lib/episode-library";
import { episodeIdPattern } from "@/lib/workflows";

export const runtime = "nodejs";
export const maxDuration = 30;

export async function GET(request: NextRequest) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    const params = request.nextUrl.searchParams;
    const section = params.get("section") || "buffer";
    const id = params.get("id");
    if (!["queue", "buffer", "archive", "trials"].includes(section) ||
        (id && (!driveIdPattern.test(id) || section === "queue"))) {
      return NextResponse.json({ error: "Invalid episode picker." }, { status: 400 });
    }
    const { root, state } = await channelFolders();
    if (params.get("music") === "true" && !id) {
      const library = await findFolder("bgm_library", state);
      const files = library ? await listFiles(library.id, false) : [];
      const tracks = files.filter((file) => /\.mp3$/i.test(file.name) && driveIdPattern.test(file.id))
        .map(({ id, name }) => ({ id, name }));
      return NextResponse.json({ tracks });
    }
    if (id) {
      const parent = await findFolder(section, root);
      const folder = parent && (await listFiles(parent.id, true)).find((row) => row.id === id);
      if (!folder) return NextResponse.json({ error: "Episode folder not found." }, { status: 404 });
      const trials = section !== "trials" && params.get("trial") === "true" ? await findFolder("trials", root) : null;
      const snapshot = trials ? await findFolder(folder.name, trials.id) : null;
      const episode = record((await getNamedJson(snapshot?.id ?? folder.id, "episode.json"))?.data);
      if (episode.episode_id !== folder.name || !episodeIdPattern.test(folder.name)) {
        return NextResponse.json({ error: "This episode has no matching saved script." }, { status: 404 });
      }
      const rows = record(episode.script).scenes;
      const scenes = Array.isArray(rows) ? rows.map(record).flatMap(({ scene_id, chapter }) =>
        typeof scene_id === "number" && Number.isSafeInteger(scene_id) && scene_id > 0
          ? [{ id: scene_id, chapter: typeof chapter === "string" ? chapter : "" }] : []) : [];
      const approval = section === "buffer" && params.get("approval") === "true" ? await episodeDetail("buffer", id) : null;
      const reviewFolder = params.get("audio") === "true" && section !== "trials" ? await findFolder("production_review", folder.id) : null;
      const files = params.get("audio") === "true" ? (await Promise.all([
        listFiles(folder.id, false), reviewFolder ? listFiles(reviewFolder.id, false) : [],
      ])).flat() : [];
      return NextResponse.json({ scenes, approvals: approval?.approvals ?? [], previewFolderId: approval?.previewFolder?.id,
        approvalUnavailableReason: approval?.approvalUnavailableReason,
        audio: files.filter((file) =>
        file.mimeType?.startsWith("audio/") || /\.(?:flac|wav|mp3)$/i.test(file.name)) });
    }
    const catalog = await getNamedJson(state, section === "archive" ? "history.json" : "books.json");
    const data = record(catalog?.data);
    const queue = Array.isArray(data.queue) ? data.queue.map(record) : [];
    if (section === "queue") {
      const items = queue.filter((entry) => entry.status === "pending").flatMap((entry) => {
        const part = typeof entry.parts_done === "number" ? entry.parts_done + 1 : 1;
        if (typeof entry.id !== "string" || part > Number(entry.parts_total ?? 1)) return [];
        const episode = `ep_${entry.id}_p${part}`;
        return episodeIdPattern.test(episode) ? [{ id: "", episode, title: String(entry.title || episode) }] : [];
      });
      return NextResponse.json({ items });
    }
    const parent = await findFolder(section, root);
    const titles = new Map(queue.map((entry) => [entry.id, entry.title]));
    const history = new Map((Array.isArray(data.uploaded) ? data.uploaded.map(record) : [])
      .map((receipt) => [receipt.episode_id, receipt.book_title]));
    const folders = parent ? await listFiles(parent.id, true) : [];
    return NextResponse.json({ items: folders.filter((folder) => episodeIdPattern.test(folder.name)).map((folder) => {
      const bookId = folder.name.slice(3).replace(/_p\d+$/, "");
      const title = history.get(folder.name) ?? titles.get(bookId);
      return { id: folder.id, episode: folder.name, title: typeof title === "string" ? title : folder.name };
    }) });
  } catch (error) {
    return apiError(error);
  }
}
