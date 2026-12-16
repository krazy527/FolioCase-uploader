import { createHash } from "node:crypto";
import { findFolder, folioCaseRoot, getNamedJson } from "@/lib/drive";

export async function channelFolders() {
  const root = await folioCaseRoot();
  const state = await findFolder("state", root);
  if (!state?.id) throw new Error("Drive state is missing. Initialize the workspace from Actions.");
  return { root, state: state.id };
}

export async function readChannel() {
  const { state } = await channelFolders();
  const saved = await getNamedJson(state, "brand.json");
  if (!saved) throw new Error("brand.json is missing. Initialize Drive state from Actions.");
  return { state, saved, revision: createHash("sha256").update(JSON.stringify(saved.data)).digest("hex") };
}
