import { channelFolders } from "@/lib/channel-store";
import { record } from "@/lib/channel-profile";
import { copyReviewFile, ensureFolder, findFolder, getJson, listFiles, putFile, type DriveFile } from "@/lib/drive";
import { approvalPattern, episodeDetail } from "@/lib/episode-library";

const rootName = "preview_versions";
const cuts = ["episode.mp4", "short.mp4"];
const boards = ["timed_storyboard.json", "short_timed_storyboard.json"];
const allowed = [...cuts, "thumbnail.jpg", ...boards];

function verifiedFiles(assets: unknown, files: DriveFile[]) {
  const manifest = record(assets);
  const matches: DriveFile[] = [];
  for (const name of allowed) {
    if (!Object.hasOwn(manifest, name) && !cuts.includes(name)) continue;
    const asset = record(manifest[name]);
    const file = files.find((f) => f.name === name && f.id === asset.id &&
      f.md5Checksum && f.md5Checksum === asset.md5Checksum);
    if (!file) return null;
    matches.push(file);
  }
  return matches;
}

export async function saveVersion(id: string, code: string) {
  const detail = await episodeDetail("buffer", id);
  if (!detail?.previewFolder || detail.folder.name !== detail.episodeId) return null;
  const preview = record(detail.previewRecords["preview.json"]);
  if (preview.episode_id !== detail.episodeId || preview.preview_sha256 !== code || !approvalPattern.test(code)) return null;
  const source = verifiedFiles(preview.assets, detail.previewFiles);
  if (!source) return null;
  const parent = await ensureFolder(rootName, id);
  const folder = await ensureFolder(code, parent);
  const existing = await listFiles(folder, false);
  // A partial copy may be retried. Write the comparison receipt only after both cuts verify.
  const files = await Promise.all(source.map(async (file) => {
    const saved = existing.find((item) => item.name === file.name && item.md5Checksum === file.md5Checksum)
      || await copyReviewFile(file, folder);
    if (!saved.id || saved.name !== file.name || saved.md5Checksum !== file.md5Checksum) return null;
    return saved;
  }));
  if (files.some((file) => !file)) return null;
  const assets = Object.fromEntries(files.flatMap((file) =>
    file ? [[file.name, { id: file.id, md5Checksum: file.md5Checksum }]] : []));
  const receipt = { episode: detail.episodeId, version: code, assets };
  await putFile(folder, "comparison.json", JSON.stringify(receipt), "application/json");
  return { id: folder, name: code };
}

export async function readVersions(section: "buffer" | "archive", id: string, variant: string) {
  const { root } = await channelFolders();
  const parent = await findFolder(section, root);
  const episode = parent && (await listFiles(parent.id, true)).find((folder) => folder.id === id);
  if (!episode) return null;
  const folder = await findFolder(rootName, episode.id);
  const variants = folder ? (await listFiles(folder.id, true)).filter((item) => approvalPattern.test(item.name)) : [];
  if (!variant) return { variants: variants.sort((a, b) => (b.modifiedTime || "").localeCompare(a.modifiedTime || "")) };
  const selected = variants.find((item) => item.id === variant);
  if (!selected) return null;
  const files = await listFiles(selected.id, false);
  const file = files.find((item) => item.name === "comparison.json");
  if (!file) return null;
  const receipt = record(await getJson(file.id));
  if (receipt.episode !== episode.name || receipt.version !== selected.name) return null;
  const previewFiles = verifiedFiles(receipt.assets, files);
  if (!previewFiles) return null;
  const previewRecords = Object.fromEntries(await Promise.all(previewFiles.filter((f) => boards.includes(f.name))
    .map(async (board) => [board.name, await getJson(board.id)])));
  return { previewFolder: selected, previewFiles, previewRecords };
}
