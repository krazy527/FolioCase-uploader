import { NextRequest, NextResponse } from "next/server";
import { apiError, requireUser } from "@/lib/api-auth";
import { githubFetch, repositoryPath } from "@/lib/github";
import { sameOrigin } from "@/lib/request-origin";
import { workflows } from "@/lib/workflows";

export const runtime = "nodejs";
const statuses = new Set(["queued", "in_progress", "completed", "success", "failure", "cancelled", "waiting", "requested", "pending", "timed_out"]);
const active = new Set(["queued", "in_progress", "waiting", "requested", "pending"]);
const retryable = new Set(["failure", "timed_out"]);
const validId = (id: unknown): id is string => typeof id === "string" && /^[1-9]\d{0,16}$/.test(id);
const allowedFlow = (name: unknown): name is keyof typeof workflows => typeof name === "string" && Object.hasOwn(workflows, name);
const workflowName = (path: unknown) => typeof path === "string" ? /^\.github\/workflows\/([^/@]+)(?:@.*)?$/.exec(path)?.[1] : null;

export async function GET(request: NextRequest) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    const params = request.nextUrl.searchParams;
    const root = `/repos/${repositoryPath()}/actions`;
    const run = params.get("run");
    if (run) {
      if (!validId(run)) return NextResponse.json({ error: "Invalid run ID." }, { status: 400 });
      const details = await githubFetch(`${root}/runs/${run}`);
      if (!allowedFlow(workflowName(details.path))) return NextResponse.json({ error: "Run is outside this pipeline." }, { status: 404 });
      const jobs = await githubFetch(`${root}/runs/${run}/jobs?per_page=100`);
      return NextResponse.json({ run: details, jobs: jobs.jobs || [] });
    }
    const workflow = params.get("workflow") || "m2_render_upload.yml";
    const page = Number(params.get("page") || 1);
    const days = Number(params.get("days") || 2);
    const status = params.get("status") || "";
    if (!allowedFlow(workflow) || !Number.isInteger(page) || page < 1 || page > 50 ||
        ![0, 2, 7, 30, 90].includes(days) || (status && !statuses.has(status))) {
      return NextResponse.json({ error: "Invalid Actions filters." }, { status: 400 });
    }
    const query = new URLSearchParams({ per_page: "20", page: String(page) });
    if (status) query.set("status", status);
    if (days) query.set("created", `>=${new Date(Date.now() - days * 86_400_000).toISOString()}`);
    const prefix = `${root}/workflows/${workflow}`;
    const [info, result] = await Promise.all([githubFetch(prefix), githubFetch(`${prefix}/runs?${query}`)]);
    return NextResponse.json({ workflow: info, runs: result.workflow_runs || [], total: result.total_count || 0 });
  } catch (error) {
    return apiError(error);
  }
}

export async function POST(request: Request) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  if (!sameOrigin(request)) return NextResponse.json({ error: "Forbidden origin" }, { status: 403 });
  try {
    const body = await request.json();
    const root = `/repos/${repositoryPath()}/actions`;
    if (body?.action === "enable" || body?.action === "disable") {
      if (!allowedFlow(body.workflow)) return NextResponse.json({ error: "Unknown pipeline workflow." }, { status: 400 });
      await githubFetch(`${root}/workflows/${body.workflow}/${body.action}`, { method: "PUT" });
      return NextResponse.json({ ok: true });
    }
    if (!validId(body?.id) || (body.action !== "cancel" && body.action !== "rerunFailed")) {
      return NextResponse.json({ error: "Invalid Actions request." }, { status: 400 });
    }
    const path = `${root}/runs/${body.id}`;
    const run = await githubFetch(path);
    if (!allowedFlow(workflowName(run.path))) return NextResponse.json({ error: "Run is outside this pipeline." }, { status: 404 });
    const cancel = body.action === "cancel";
    if (cancel ? !active.has(run.status) : run.status !== "completed" || !retryable.has(run.conclusion)) {
      return NextResponse.json({ error: "The run changed and this action is no longer available." }, { status: 409 });
    }
    await githubFetch(`${path}/${cancel ? "cancel" : "rerun-failed-jobs"}`, { method: "POST" });
    return NextResponse.json({ ok: true }, { status: 202 });
  } catch (error) {
    if (error instanceof SyntaxError) return NextResponse.json({ error: "Invalid Actions JSON." }, { status: 400 });
    return apiError(error);
  }
}
