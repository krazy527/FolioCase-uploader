import { fileMetadata, folioCaseRoot, type DriveFile } from "@/lib/drive";

export async function channelMedia(fileId: string): Promise<DriveFile | null> {
  const root = await folioCaseRoot();
  const file = await fileMetadata(fileId);
  if (file.trashed || !file.parents?.length) return null;
  const visited = new Set([file.id]);
  let current = file;
  for (let depth = 0; depth < 16; depth++) {
    const parent = current.parents?.[0];
    if (!parent || visited.has(parent)) return null;
    if (parent === root) return file;
    visited.add(parent);
    current = await fileMetadata(parent);
    if (current.trashed || current.mimeType !== "application/vnd.google-apps.folder") return null;
  }
  return null;
}
