const owner = process.env.GITHUB_OWNER || "krazy527";
const repo = process.env.GITHUB_REPO || "FolioCase-uploader";
const api = "https://api.github.com";

export function repositoryPath() {
  return `${owner}/${repo}`;
}

export async function githubFetch(path: string, init: RequestInit = {}) {
  const token = process.env.FOLIOCASE_GITHUB_TOKEN || process.env.GITHUB_TOKEN;
  if (!token) throw new Error("GITHUB_TOKEN is not configured");
  const response = await fetch(`${api}${path}`, {
    ...init,
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${token}`,
      "X-GitHub-Api-Version": "2022-11-28",
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      ...init.headers,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    const hint = response.status === 403
      ? "Check the PAT repository selection and Actions, Secrets, Variables, and Contents permissions. In Codespaces, the inherited GITHUB_TOKEN may override your env file; use FOLIOCASE_GITHUB_TOKEN."
      : response.status === 401 ? "The repository token is invalid or expired."
      : response.status === 404 ? "Repository or workflow not found, or the token cannot access it."
      : "The GitHub request failed. Try again or inspect the GitHub run.";
    throw new Error(`GitHub API ${response.status}: ${hint}`);
  }
  if (response.status === 204) return null;
  const body = await response.text();
  return body ? JSON.parse(body) : null;
}

export async function dispatchWorkflow(workflow: string, inputs: Record<string, string | boolean> = {}) {
  return githubFetch(`/repos/${owner}/${repo}/actions/workflows/${workflow}/dispatches`, {
    method: "POST",
    body: JSON.stringify({ ref: "main", inputs }),
  });
}
