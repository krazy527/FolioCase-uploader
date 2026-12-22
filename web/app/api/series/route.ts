import { NextResponse } from "next/server";
import { apiError, requireUser } from "@/lib/api-auth";
import { findFolder, folioCaseRoot, getNamedJson, listFiles, putFile, renameFile } from "@/lib/drive";
import { sameOrigin } from "@/lib/request-origin";
import {
  applySeriesChange, seriesId, seriesRevision, validPortrait, validRecord, type SeriesChange, type SeriesRecord,
} from "@/lib/series";

export const runtime = "nodejs";
const MAX_REQUEST_CHARS = 6_000_000;

async function seriesFolders() {
  const root = await folioCaseRoot();
  const parent = await findFolder("series", root);
  return parent ? (await listFiles(parent.id, true)).filter((folder) => seriesId.test(folder.name)) : [];
}

async function readSeries(folderId: string, id: string) {
  const file = await getNamedJson(folderId, "series.json");
  if (!file || !validRecord(file.data, id)) return null;
  return { fileId: file.id, record: file.data as SeriesRecord, revision: seriesRevision(file.data) };
}

export async function GET() {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    const folders = await seriesFolders();
    const series = [];
    for (const folder of folders) {
      const saved = await readSeries(folder.id, folder.name);
      series.push(saved ? { record: saved.record, revision: saved.revision }
        : { record: null, series_id: folder.name, error: "series.json is missing or has an unsupported format." });
    }
    return NextResponse.json({ series });
  } catch (error) { return apiError(error); }
}

export async function POST(request: Request) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  if (!sameOrigin(request)) return NextResponse.json({ error: "Forbidden origin" }, { status: 403 });
  try {
    // A 4 MB JPEG is about 5.4 MB as base64; refuse anything larger before parsing it.
    const raw = await request.text();
    if (raw.length > MAX_REQUEST_CHARS) return NextResponse.json({ error: "Upload a JPEG portrait of 4 MB or less." }, { status: 413 });
    const body = JSON.parse(raw);
    const id = typeof body?.series_id === "string" ? body.series_id : "";
    if (!seriesId.test(id)) return NextResponse.json({ error: "Invalid series ID." }, { status: 400 });
    const folder = (await seriesFolders()).find((row) => row.name === id);
    const saved = folder && await readSeries(folder.id, id);
    if (!folder || !saved) return NextResponse.json({ error: "Series not found." }, { status: 404 });
    if (body.revision !== saved.revision) {
      return NextResponse.json({ error: "This series changed in Drive. Reload before saving." }, { status: 409 });
    }
    if (body.action === "replacePortrait") return replacePortrait(folder.id, saved, body);
    const result = applySeriesChange(saved.record, body as SeriesChange);
    if ("error" in result) return NextResponse.json({ error: result.error }, { status: 400 });
    if (result.retire) await retirePortrait(result.retire);
    await putFile(folder.id, "series.json", JSON.stringify(result.record, null, 2), "application/json", saved.fileId);
    return NextResponse.json({ ok: true });
  } catch (error) {
    if (error instanceof SyntaxError) return NextResponse.json({ error: "Invalid request." }, { status: 400 });
    return apiError(error);
  }
}

/** Rename a retired portrait so the next release writes a fresh one instead of reusing this file. */
async function retirePortrait(fileId: string) {
  const stamp = new Date().toISOString().replace(/[:.]/g, "-");
  await renameFile(fileId, `retired-${stamp}.jpg`);
}

async function replacePortrait(folderId: string, saved: { fileId: string; record: SeriesRecord }, body: Record<string, unknown>) {
  const characterId = typeof body.character_id === "string" ? body.character_id : "";
  const portrait = saved.record.characters[characterId];
  if (!portrait) return NextResponse.json({ error: "This character has no saved portrait to replace." }, { status: 400 });
  const bytes = Buffer.from(typeof body.image === "string" ? body.image : "", "base64");
  if (!validPortrait(bytes)) return NextResponse.json({ error: "Upload a JPEG portrait of 4 MB or less." }, { status: 400 });
  const characters = await findFolder("characters", folderId);
  if (!characters) return NextResponse.json({ error: "The series characters folder is missing." }, { status: 404 });
  const existing = (await listFiles(characters.id, false)).find((file) => file.id === portrait.file_id);
  const uploaded = await putFile(characters.id, `${characterId}.jpg`, bytes, "image/jpeg", existing?.id);
  const now = new Date().toISOString();
  const record = { ...saved.record, characters: { ...saved.record.characters, [characterId]: {
    ...portrait, file_id: uploaded.id, approved: true, approved_at: now, replaced_at: now } } };
  await putFile(folderId, "series.json", JSON.stringify(record, null, 2), "application/json", saved.fileId);
  return NextResponse.json({ ok: true });
}
