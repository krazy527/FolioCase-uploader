import { NextResponse } from "next/server";
import { requireUser, apiError } from "@/lib/api-auth";
import { githubFetch, repositoryPath } from "@/lib/github";
import { findFolder, folioCaseRoot, getNamedJson, listFiles } from "@/lib/drive";
import { workflows } from "@/lib/workflows";
import { quotaSummary } from "@/lib/quota";

export const runtime = "nodejs";
export const maxDuration = 30;

async function optionalBalance(provider: "elevenLabs" | "pollinations", url: string, key: string | undefined, header: string) {
  if (!key) return { state: "not_configured" };
  const response = await fetch(url, { headers: { [header]: key }, cache: "no-store", signal: AbortSignal.timeout(8000) });
  if (!response.ok) return { state: "unavailable", detail: `Provider returned ${response.status}` };
  return { state: "ok", data: quotaSummary(provider, await response.json()) };
}

async function driveSummary() {
  const root = await folioCaseRoot();
  const buffer = await findFolder("buffer", root);
  const state = await findFolder("state", root);
  if (!state?.id) throw new Error("FolioCase/state folder was not found");
  const history = await getNamedJson(state.id, "history.json");
  const bufferCount = buffer?.id ? (await listFiles(buffer.id, true)).length : 0;
  // A GitHub catalog failure must not hide successfully loaded channel history.
  try {
  const bgm = await findFolder("bgm_library", state.id);
  const sfx = await findFolder("sfx_library", state.id);
  const audio = await githubFetch(`/repos/${repositoryPath()}/contents/src/youtube_audio_library.json`) as { content?: string };
  if (!audio.content) throw new Error("Unable to read the audio library from GitHub");
  const catalog = JSON.parse(Buffer.from(audio.content, "base64").toString("utf8"));
  const expected = new Set<string>();
  for (const categories of Object.values(catalog) as Array<Record<string, Array<{ track: string; artist: string }>>>) {
    for (const tracks of Object.values(categories)) {
      for (const item of tracks) expected.add(`${item.track} - ${item.artist}.mp3`);
    }
  }
  const currentBgm = bgm?.id ? await listFiles(bgm.id, false) : [];
  const currentSfx = sfx?.id ? await listFiles(sfx.id, false) : [];
  const names = new Set(currentBgm.map((file) => file.name));
  return {
    bufferCount,
    history: history?.data || null,
    assets: {
      expectedBgm: expected.size,
      presentBgm: [...expected].filter((name) => names.has(name)).length,
      missingBgm: [...expected].filter((name) => !names.has(name)),
      unexpectedBgm: currentBgm.map((file) => file.name).filter((name) => !expected.has(name)),
      sfxCount: currentSfx.length,
    },
  };
  } catch (error) {
    return { bufferCount, history: history?.data || null, assets: null,
      assetError: error instanceof Error ? error.message : "Asset catalog unavailable" };
  }
}

export async function GET() {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    const repoPath = repositoryPath();
    const [workflowResult, driveResult, elevenLabs, pollinations] = await Promise.all([
      Promise.all(Object.keys(workflows).map(async (workflow) => {
        const data = await githubFetch(`/repos/${repoPath}/actions/workflows/${workflow}/runs?per_page=1`);
        const run = data.workflow_runs?.[0] || null;
        if (!run || run.conclusion !== "failure") return [workflow, run] as const;
        const jobs = await githubFetch(`/repos/${repoPath}/actions/runs/${run.id}/jobs?per_page=100`);
        const failed = (jobs.jobs || []).flatMap((job: { name: string; steps?: Array<{ name: string; conclusion: string | null }> }) =>
          (job.steps || []).filter((step) => step.conclusion === "failure").map((step) => `${job.name}: ${step.name}`));
        return [workflow, { ...run, failureSummary: failed.join("; ") || "Run failed; check the GitHub Actions log." }] as const;
      })).then((rows) => ({ state: "ok", runs: Object.fromEntries(rows) })).catch((error) => ({ state: "unavailable", detail: error instanceof Error ? error.message : "GitHub unavailable" })),
      driveSummary().then((data) => ({ state: "ok", data })).catch((error) => ({ state: "unavailable", detail: error instanceof Error ? error.message : "Drive unavailable" })),
      optionalBalance("elevenLabs", "https://api.elevenlabs.io/v1/user/subscription", process.env.ELEVENLABS_PAID_API_KEY, "xi-api-key").catch(() => ({ state: "unavailable" })),
      optionalBalance("pollinations", "https://gen.pollinations.ai/account/balance", process.env.POLLINATIONS_API_KEY ? `Bearer ${process.env.POLLINATIONS_API_KEY}` : undefined, "Authorization").catch(() => ({ state: "unavailable" })),
    ]);
    return NextResponse.json({ workflows: workflowResult, drive: driveResult, elevenLabs, pollinations });
  } catch (error) {
    return apiError(error);
  }
}
