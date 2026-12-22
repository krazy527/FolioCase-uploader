import { randomUUID } from "node:crypto";
import { NextResponse } from "next/server";
import { apiError, requireUser } from "@/lib/api-auth";
import { authoredQueueEntry } from "@/lib/authored-queue";
import { creativeModeProblem, record } from "@/lib/channel-profile";
import { readPresets } from "@/lib/creative-presets";
import { readChannel } from "@/lib/channel-store";
import { getNamedJson, putFile } from "@/lib/drive";
import { sameOrigin } from "@/lib/request-origin";

export const runtime = "nodejs";

export async function POST(request: Request) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  if (!sameOrigin(request)) return NextResponse.json({ error: "Forbidden origin" }, { status: 403 });
  try {
    const raw = await request.text();
    if (raw.length > 130_000) return NextResponse.json({ error: "Authored episode exceeds the size limit." }, { status: 413 });
    const draft = JSON.parse(raw);
    const { state, saved } = await readChannel();
    const kids = record(record(saved.data).content).made_for_kids === true;
    let snapshot;
    if (draft?.creative_preset_id) {
      const library = await readPresets(state);
      const selected = library.presets.find((row) => row.id === draft.creative_preset_id);
      if (!selected || selected.version !== draft.creative_preset_version || selected.base !== draft.preset) {
        return NextResponse.json({ error: "The chosen preset changed. Reload and select it again." }, { status: 409 });
      }
      // Pin the server's exact copy so later edits cannot change an existing queue entry.
      snapshot = selected;
    }
    const language = record(record(saved.data).content).youtube_language || "hi";
    const modeProblem = creativeModeProblem(record(record(saved.data).content).creative_mode, record(draft));
    if (modeProblem) return NextResponse.json({ error: modeProblem }, { status: 400 });
    const item = authoredQueueEntry(draft, `authored_${randomUUID().replaceAll("-", "")}`, kids, String(language));
    if (!item) return NextResponse.json({ error: "Check the format, credit, rights and brief or 2-24 scenes. Explainers need source material. Children’s stories require Made for Kids." }, { status: 400 });
    if (snapshot?.genre && record(record(item.content_submission).story_profile).genre !== snapshot.genre) {
      return NextResponse.json({ error: "This preset uses a genre profile. Choose the same genre for the episode." }, { status: 400 });
    }
    if (snapshot) Object.assign(item.content_submission, { creative_preset: snapshot });
    if (record(item.content_submission).input_kind === "brief" && !/^(hi|en)(-|$)/i.test(String(language))) {
      return NextResponse.json({ error: "Brief writing currently supports Hindi and English." }, { status: 400 });
    }
    const books = await getNamedJson(state, "books.json");
    const queue = books?.data?.queue;
    if (!Array.isArray(queue)) return NextResponse.json({ error: "Initialize the Drive queue first." }, { status: 409 });
    if (queue.length >= 500) return NextResponse.json({ error: "The queue is full." }, { status: 409 });
    const story = record(record(item.content_submission).story_profile);
    if (story.series_id && story.episode_number !== undefined && queue.some((row: unknown) => {
      const other = record(record(record(row).content_submission).story_profile);
      return other.series_id === story.series_id && other.episode_number === story.episode_number;
    })) {
      return NextResponse.json({ error: `Episode ${story.episode_number} of ${story.series_id} is already in the queue.` },
        { status: 409 });
    }
    await putFile(state, "books.json", JSON.stringify({ ...books?.data, queue: [...queue, item] }, null, 2), "application/json", books?.id);
    return NextResponse.json({ ok: true, episodeId: `ep_${item.id}_p1` }, { status: 201 });
  } catch (error) {
    if (error instanceof SyntaxError) return NextResponse.json({ error: "Invalid authored episode JSON." }, { status: 400 });
    return apiError(error);
  }
}
