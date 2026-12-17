import { githubFetch, repositoryPath } from "@/lib/github";

type Catalog = Record<string, Record<string, Array<{ track: string; artist: string }>>>;

export async function expectedMusicFiles() {
  const path = `/repos/${repositoryPath()}/contents/src`;
  const response: { content?: string } = await githubFetch(`${path}/foliocase/audio/youtube_audio_library.json`).catch((error) => {
    // A portal deployment can precede the source move in its configured repository.
    if (error instanceof Error && error.message.startsWith("GitHub API 404:")) {
      return githubFetch(`${path}/youtube_audio_library.json`);
    }
    throw error;
  });
  if (!response.content) throw new Error("Unable to read the audio library from GitHub");
  const catalog = JSON.parse(Buffer.from(response.content, "base64").toString("utf8")) as Catalog;
  const expected = new Set<string>();
  for (const categories of Object.values(catalog)) {
    for (const tracks of Object.values(categories)) {
      for (const { track, artist } of tracks) expected.add(`${track} - ${artist}.mp3`);
    }
  }
  return expected;
}
