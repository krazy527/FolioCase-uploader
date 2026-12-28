import { NextRequest, NextResponse } from "next/server";
import { apiError, requireUser } from "@/lib/api-auth";
import { cleanElevenLabsModel, elevenLabsModels } from "@/lib/elevenlabs-model";
import { githubFetch, repositoryPath } from "@/lib/github";
import { runtimeVariable, runtimeVariableNames } from "@/lib/runtime-variables";

// Use the CommonJS export: libsodium-wrappers 0.7.16's ESM entry imports a missing file.
const sodium: typeof import("libsodium-wrappers") = require("libsodium-wrappers");

export const runtime = "nodejs";

const variableNames = runtimeVariableNames;
const secretNames = [
  "ELEVENLABS_PAID_API_KEY",
  "ELEVENLABS_UNFUNDED_API_KEY",
  "CLOUDFLARE_API_TOKEN",
  "CLOUDFLARE_ACCOUNT_ID",
  "POLLINATIONS_API_KEY",
  "OPENAI_API_KEY",
  "GEMINI_API_KEY",
  "GOOGLE_DRIVE_REFRESH_TOKEN",
  "GOOGLE_YT_REFRESH_TOKEN",
] as const;

export async function GET() {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    const path = repositoryPath();
    const [variables, secrets] = await Promise.all([
      githubFetch(`/repos/${path}/actions/variables?per_page=100`),
      githubFetch(`/repos/${path}/actions/secrets?per_page=100`),
    ]);
    return NextResponse.json({
      variables: variableNames.map((name) => {
        const found = variables.variables?.find((item: { name: string }) => item.name === name);
        const value = found?.value ?? "";
        return { name, value: name === "FOLIOCASE_ELEVENLABS_MODEL" ? cleanElevenLabsModel(value) : value };
      }),
      secrets: secretNames.map((name) => {
        const found = secrets.secrets?.find((item: { name: string; updated_at: string }) => item.name === name);
        return { name, configured: Boolean(found), updated_at: found?.updated_at ?? null };
      }),
    });
  } catch (error) {
    return apiError(error);
  }
}

export async function PUT(request: NextRequest) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    const body = await request.json();
    const path = repositoryPath();
    if (typeof body.name !== "string" || typeof body.value !== "string" || body.value.length > 10_000) {
      return NextResponse.json({ error: "Invalid setting payload" }, { status: 400 });
    }
    if ((variableNames as readonly string[]).includes(body.name)) {
      const value = body.name === "FOLIOCASE_ELEVENLABS_MODEL" ? cleanElevenLabsModel(body.value) : body.value;
      if (body.name === "FOLIOCASE_ELEVENLABS_MODEL" && !elevenLabsModels.some((model) => model === value)) {
        return NextResponse.json({ error: "Choose a supported ElevenLabs model." }, { status: 400 });
      }
      const choices = runtimeVariable(body.name)?.choices;
      if (choices && !choices.includes(value)) {
        return NextResponse.json({ error: `Choose one of: ${choices.join(", ")}.` }, { status: 400 });
      }
      const current = await githubFetch(`/repos/${path}/actions/variables?per_page=100`);
      const exists = current.variables?.some((item: { name: string }) => item.name === body.name);
      await githubFetch(
        `/repos/${path}/actions/variables${exists ? `/${encodeURIComponent(body.name)}` : ""}`,
        { method: exists ? "PATCH" : "POST", body: JSON.stringify(exists ? { value } : { name: body.name, value }) },
      );
      return NextResponse.json({ ok: true });
    }
    if (!(secretNames as readonly string[]).includes(body.name)) {
      return NextResponse.json({ error: "Setting is not allow-listed" }, { status: 400 });
    }
    if (!body.value) return NextResponse.json({ error: "Secret value cannot be empty" }, { status: 400 });
    const keyData = await githubFetch(`/repos/${path}/actions/secrets/public-key`);
    await sodium.ready;
    const encrypted = sodium.crypto_box_seal(
      sodium.from_string(body.value),
      sodium.from_base64(keyData.key, sodium.base64_variants.ORIGINAL),
    );
    await githubFetch(`/repos/${path}/actions/secrets/${encodeURIComponent(body.name)}`, {
      method: "PUT",
      body: JSON.stringify({
        encrypted_value: sodium.to_base64(encrypted, sodium.base64_variants.ORIGINAL),
        key_id: keyData.key_id,
      }),
    });
    return NextResponse.json({ ok: true });
  } catch (error) {
    return apiError(error);
  }
}
