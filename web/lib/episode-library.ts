import { channelFolders } from "@/lib/channel-store";
import { record } from "@/lib/channel-profile";
import { findFolder, getJson, getNamedJson, listFiles, type DriveFile } from "@/lib/drive";

export const episodeSections = ["buffer", "archive", "trials", "history"] as const;
export type EpisodeSection = typeof episodeSections[number];
type FolderSection = Exclude<EpisodeSection, "history">;
type JsonObject = Record<string, unknown>;
export const approvalPattern = /^[a-f\d]{64}$/;
export const driveIdPattern = /^[\w-]{10,200}$/;
const PAGE_SIZE = 16;

function uploadRows(saved: unknown): JsonObject[] {
  const value = record(saved).uploaded;
  return Array.isArray(value) ? value.map(record) : [];
}

function searchable(value: unknown, query: string) {
  return typeof value === "string" && value.toLocaleLowerCase().includes(query);
}

function paged<T>(rows: T[], page: number) {
  return { items: rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE), page, total: rows.length, pages: Math.max(1, Math.ceil(rows.length / PAGE_SIZE)) };
}

export async function episodeIndex(section: EpisodeSection, query: string, page: number) {
  const { root, state } = await channelFolders();
  const needsHistory = section === "history" || section === "archive";
  const ledger = needsHistory ? await getNamedJson(state, "history.json") : null;
  const rows = uploadRows(ledger?.data);
  if (section === "history") {
    return paged(rows.filter((entry) => [entry.episode_id, entry.book_title, entry.category,
      entry.youtube_video_id, entry.short_video_id].some((value) => searchable(value, query))).reverse(), page);
  }
  const folder = await findFolder(section, root);
  if (!folder) return paged([], page);
  const receipts = new Map(rows.map((receipt) => [receipt.episode_id, receipt]));
  const folders = (await listFiles(folder.id, true))
    .filter((entry) => !query || [entry.name, receipts.get(entry.name)?.book_title, receipts.get(entry.name)?.category].some((value) => searchable(value, query)))
    .sort((a, b) => (b.modifiedTime || "").localeCompare(a.modifiedTime || "") || a.name.localeCompare(b.name));
  const pagination = paged(folders, page);
  const items = await Promise.all(pagination.items.map(async (item) => {
    const receipt = receipts.get(item.name);
    try {
      const saved = await getNamedJson(item.id, "episode.json");
      const episode = record(saved?.data);
      const upload = record(episode.youtube_upload);
      const editorial = record(episode.editorial_review);
      const runtime = record(episode.duration_review);
      return { ...item, title: episode.book_title ?? receipt?.book_title ?? item.name,
        status: editorial.status === "held" || runtime.status === "needs_review" ? "needs_review" : episode.status ?? "folder_only",
        category: episode.category ?? receipt?.category, format: record(episode.content_profile).preset,
        publishAt: upload.publish_at ?? receipt?.publish_at };
    } catch {
      return { ...item, title: receipt?.book_title ?? item.name, status: "unavailable" };
    }
  }));
  return { ...pagination, items };
}

async function namedFiles(files: DriveFile[], names: string[]) {
  return Object.fromEntries(await Promise.all(names.flatMap((name) => {
    const file = files.find((candidate) => candidate.name === name);
    return file ? [getJson(file.id).then((data) => [name, data] as const).catch(() => [name, { read_error: "File could not be read." }] as const)] : [];
  })));
}

export async function episodeDetail(section: FolderSection, id: string, variant = "") {
  const { root, state } = await channelFolders();
  const parent = await findFolder(section, root);
  if (!parent) return null;
  const folder = (await listFiles(parent.id, true)).find((entry) => entry.id === id);
  if (!folder) return null;
  const files = await listFiles(id, false);
  const receiptFiles = files.filter((file) => /^cost_receipt_(m1|m2)_[\w-]+\.json$/.test(file.name))
    .sort((a, b) => (b.modifiedTime || "").localeCompare(a.modifiedTime || ""));
  const records = await namedFiles(files, [
    "episode.json", "script_progress.json", "editorial_review.json", "editorial_suggestions.json",
    "editorial_decision.json", "cost_receipt.json", "timed_storyboard.json", "short_timed_storyboard.json",
    "selection.json", "title_packaging.json", "production_plan.json",
    ...receiptFiles.slice(0, 12).map((file) => file.name),
  ]);
  const renderRoot = section === "trials" ? await findFolder("renders", id) : null;
  const variants = renderRoot ? await listFiles(renderRoot.id, true) : [];
  variants.sort((a, b) => (b.modifiedTime || "").localeCompare(a.modifiedTime || ""));
  if (variant && (section !== "trials" || !variants.some((folder) => folder.id === variant))) return null;
  const previewFolder = section === "trials"
    ? (variant ? variants.find((folder) => folder.id === variant) : variants[0])
    : await findFolder("production_review", id);
  const previewFiles = previewFolder ? await listFiles(previewFolder.id, false) : [];
  const previewRecords = await namedFiles(previewFiles, ["preview.json", "approved_preview.json", "approval_options.json",
    "outline.json", "timed_storyboard.json", "short_timed_storyboard.json"]);
  const preview = record(previewRecords["preview.json"]);
  const storedEpisode = record(records["episode.json"]);
  const release = record(storedEpisode.youtube_upload);
  const fileMatches = ([name, row]: [string, unknown]) => {
    const asset = record(row);
    return previewFiles.some((file) => file.name === name && file.id === asset.id && file.md5Checksum && file.md5Checksum === asset.md5Checksum);
  };
  const assets = Object.entries(record(preview.assets));
  const brand = section === "buffer" ? await getNamedJson(state, "brand.json") : null;
  let approvalUnavailableReason: string | undefined;
  if (section === "buffer") {
    if (release.youtube_video_id || release.short_status || release.approved_preview_sha256) {
      approvalUnavailableReason = "This episode already has a release receipt. Follow its upload in Actions.";
    } else if (record(record(brand?.data).content).publication_mode === "private") {
      approvalUnavailableReason = "Channel settings use Private previews only. Select Approve every new preview to enable scheduling after review.";
    } else if (storedEpisode.status !== "buffered") {
      approvalUnavailableReason = "This draft needs to reach Buffered status in M1 before it can be scheduled.";
    } else if (!previewFolder) {
      approvalUnavailableReason = "Run M2 Drive Preview for this episode to prepare both cuts for approval.";
    } else if (preview.episode_id !== storedEpisode.episode_id || preview.episode_id !== folder.name ||
        typeof preview.preview_sha256 !== "string" || !approvalPattern.test(preview.preview_sha256)) {
      approvalUnavailableReason = "The preview manifest is missing, unreadable, or belongs to a different episode. Run Drive Preview again.";
    } else if (storedEpisode.creator_edit_id && storedEpisode.creator_edit_id !== record(preview.metadata).creator_edit_id) {
      approvalUnavailableReason = "This episode was edited after the saved preview. Run M2 Drive Preview again before approving.";
    } else if (!["episode.mp4", "thumbnail.jpg", "captions.srt", "short.mp4"].every((name) => Object.hasOwn(record(preview.assets), name)) ||
        !assets.every(fileMatches)) {
      approvalUnavailableReason = "The saved preview files are incomplete or have changed. Run Drive Preview again and review both new cuts.";
    }
  }
  const canApprove = section === "buffer" && !approvalUnavailableReason;
  const approvalOptions = record(previewRecords["approval_options.json"]);
  const options = approvalOptions.preview_sha256 === preview.preview_sha256 && Array.isArray(approvalOptions.titles)
    ? approvalOptions.titles.map(record).filter((option) => typeof option.title === "string" && approvalPattern.test(String(option.code))) : [];
  const defaultTitle = record(record(preview.metadata).long).title;
  const approvals = canApprove ? [{ title: defaultTitle || storedEpisode.book_title, code: preview.preview_sha256 }, ...options] : [];
  return { folder, files, records, previewFolder, previewFiles, previewRecords, variants, approvals, approvalUnavailableReason,
    episodeId: storedEpisode.episode_id };
}
