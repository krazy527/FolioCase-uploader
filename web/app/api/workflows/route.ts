import { NextRequest, NextResponse } from "next/server";
import { requireUser, apiError } from "@/lib/api-auth";
import { dispatchWorkflow, githubFetch, repositoryPath } from "@/lib/github";
import { workflowInputIssue, workflows } from "@/lib/workflows";

export const runtime = "nodejs";

export async function GET() {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    const path = repositoryPath();
    const results = await Promise.all(Object.keys(workflows).map(async (workflow) => {
      const data = await githubFetch(`/repos/${path}/actions/workflows/${workflow}/runs?per_page=5`);
      const runs = await Promise.all((data.workflow_runs || []).map(async (run: Record<string, unknown>) => {
        if (run.status !== "in_progress" && run.status !== "queued") return run;
        const jobs = await githubFetch(`/repos/${path}/actions/runs/${run.id}/jobs?per_page=100`);
        return { ...run, jobs: jobs.jobs || [] };
      }));
      return [workflow, runs] as const;
    }));
    return NextResponse.json(Object.fromEntries(results));
  } catch (error) {
    return apiError(error);
  }
}

export async function POST(request: NextRequest) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    const body = await request.json();
    const workflow = body?.workflow as keyof typeof workflows;
    const config = Object.hasOwn(workflows, workflow) ? workflows[workflow] : undefined;
    if (!config || !body.inputs || typeof body.inputs !== "object" || Array.isArray(body.inputs)) {
      return NextResponse.json({ error: "Invalid workflow or inputs" }, { status: 400 });
    }
    const inputs: Record<string, string | boolean> = {};
    for (const [key, value] of Object.entries(body.inputs as Record<string, unknown>)) {
      const options = Object.hasOwn(config.inputs, key) ? config.inputs[key as keyof typeof config.inputs] : undefined;
      if (!options) return NextResponse.json({ error: `Unexpected workflow input: ${key}` }, { status: 400 });
      if (options === "text") {
        if (typeof value !== "string" || value.length > 500) return NextResponse.json({ error: `Invalid value for ${key}` }, { status: 400 });
        if (value && key === "trial_scene" && (!/^[1-9]\d?$/.test(value) || Number(value) > 24)) {
          return NextResponse.json({ error: "Enter a trial scene number from 1 to 24." }, { status: 400 });
        }
        if (value && key === "approve_preview" && !/^[a-f\d]{64}$/.test(value)) {
          return NextResponse.json({ error: "Enter the exact approval code from the saved preview." }, { status: 400 });
        }
        if (value) inputs[key] = value;
      } else if (options === "boolean") {
        if (typeof value !== "boolean") return NextResponse.json({ error: `Invalid value for ${key}` }, { status: 400 });
        inputs[key] = value;
      } else {
        if (typeof value !== "string" || !(options as readonly string[]).includes(value)) {
          return NextResponse.json({ error: `Invalid selection for ${key}` }, { status: 400 });
        }
        inputs[key] = value;
      }
    }
    const issue = workflowInputIssue(workflow, inputs);
    if (issue) return NextResponse.json({ error: issue }, { status: 400 });
    await dispatchWorkflow(workflow, inputs);
    return NextResponse.json({ ok: true }, { status: 202 });
  } catch (error) {
    return apiError(error);
  }
}
