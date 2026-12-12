import { createSign } from "node:crypto";
import { quotaSummary } from "@/lib/quota";
import type { ProviderUsage, UsageMetric } from "@/lib/usage-types";

type ObjectData = Record<string, unknown>;
const object = (value: unknown): ObjectData => value && typeof value === "object" && !Array.isArray(value) ? value as ObjectData : {};
const array = (value: unknown): unknown[] => Array.isArray(value) ? value : [];
function number(value: unknown): number | undefined {
  if ((typeof value !== "number" && typeof value !== "string") || (typeof value === "string" && !value.trim())) return undefined;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}
function metric(label: string, value: unknown, unit: string, basis: UsageMetric["basis"] = "reported"): UsageMetric[] {
  const parsed = number(value);
  return parsed === undefined ? [] : [{ label, value: parsed, unit, basis }];
}

class UsageError extends Error {}
async function json(url: string, init: RequestInit, signal: AbortSignal): Promise<ObjectData> {
  const response = await fetch(url, { ...init, signal, cache: "no-store", redirect: "error" });
  if (!response.ok) {
    throw new UsageError(response.status === 401 || response.status === 403
      ? `Provider returned HTTP ${response.status}. Check reporting credentials, read permissions, API enablement and selected account/project.`
      : response.status === 429 ? "Provider rate limit reached. Wait before refreshing."
      : `Provider reporting request failed (HTTP ${response.status}).`);
  }
  return object(await response.json());
}
const bearer = (token: string) => ({ Authorization: `Bearer ${token}` });
function missing(card: ProviderUsage, detail: string): ProviderUsage { return { ...card, state: "not_configured", detail }; }

async function basic(card: ProviderUsage, signal: AbortSignal): Promise<ProviderUsage> {
  const eleven = card.id === "elevenlabs";
  const key = eleven ? process.env.ELEVENLABS_PAID_API_KEY : process.env.POLLINATIONS_API_KEY;
  if (!key) return missing(card, "Add the server-side reporting key to enable this balance card.");
  const raw = await json(eleven ? "https://api.elevenlabs.io/v1/user/subscription" : "https://gen.pollinations.ai/account/balance", {
    headers: eleven ? { "xi-api-key": key } : bearer(key),
  }, signal);
  const quota = quotaSummary(eleven ? "elevenLabs" : "pollinations", raw);
  const metrics = eleven ? [
    ...metric("Characters remaining", quota.remaining, "characters"), ...metric("Characters used", quota.used, "characters"), ...metric("Period limit", quota.limit, "characters"),
  ] : [
    ...metric("Balance visible to this key", quota.remaining, "USD"), ...metric("Quest balance", quota.quest, "USD"), ...metric("Paid balance", quota.paid, "USD"),
  ];
  return { ...card, state: metrics.length ? "ok" : "no_data", metrics,
    detail: eleven ? `Current subscription period${quota.tier ? ` · Plan: ${quota.tier}` : ""}. Remaining characters are limit minus usage; overage billing can differ.`
      : "The visible balance may be a key-specific budget, not the account total. Quest/paid breakdown requires account:usage and is shown only when supplied.",
  };
}

async function openai(card: ProviderUsage, signal: AbortSignal, now: Date): Promise<ProviderUsage> {
  const key = process.env.OPENAI_ADMIN_KEY;
  if (!key) return missing(card, "OpenAI reporting requires OPENAI_ADMIN_KEY. The normal OPENAI_API_KEY used for generation is not enough.");
  const start = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1) / 1000;
  const params = new URLSearchParams({ start_time: String(start), end_time: String(Math.floor(now.getTime() / 1000)), bucket_width: "1d", limit: "31" });
  if (process.env.OPENAI_PROJECT_ID) params.append("project_ids", process.env.OPENAI_PROJECT_ID);
  async function buckets(endpoint: string) {
    const results: ObjectData[] = [];
    const query = new URLSearchParams(params);
    for (let page = 0; page < 5; page++) {
      const data = await json(`https://api.openai.com/v1/organization/${endpoint}?${query}`, { headers: bearer(key!) }, signal);
      if (!Array.isArray(data.data)) throw new UsageError("OpenAI reporting response did not contain usage buckets.");
      for (const bucket of data.data) {
        const rows = object(bucket).results;
        if (!Array.isArray(rows)) throw new UsageError("OpenAI reporting returned an unsupported result format.");
        results.push(...rows.map(object));
      }
      if (data.has_more !== true) return results;
      if (typeof data.next_page !== "string") break;
      query.set("page", data.next_page);
    }
    throw new UsageError("OpenAI reporting result was truncated. Narrow the project scope before retrying.");
  }
  // Independent reports: one permission failure should not hide the other report.
  const [costs, tokens] = await Promise.allSettled([buckets("costs"), buckets("usage/completions")]);
  const metrics: UsageMetric[] = [];
  if (costs.status === "fulfilled") {
    const currencies = new Map<string, number>();
    for (const row of costs.value) {
      const amount = object(row.amount);
      const value = number(amount.value);
      if (value === undefined || typeof amount.currency !== "string") throw new UsageError("OpenAI returned an unsupported cost format.");
      const currency = amount.currency.toUpperCase();
      currencies.set(currency, (currencies.get(currency) || 0) + value);
    }
    if (!costs.value.length) currencies.set("USD", 0);
    for (const [currency, value] of currencies) metrics.push(...metric("Month-to-date spend", value, currency));
    const budget = number(process.env.OPENAI_MONTHLY_BUDGET_USD);
    const usd = currencies.get("USD");
    if (budget !== undefined && budget > 0 && usd !== undefined && currencies.size === 1) {
      metrics.push(...metric("Configured monthly budget", budget, "USD", "estimated"), ...metric("Budget remaining (not prepaid credit)", Math.max(0, budget - usd), "USD", "estimated"));
    }
  }
  if (tokens.status === "fulfilled") {
    let input = 0, output = 0;
    for (const row of tokens.value) {
      const incoming = number(row.input_tokens), outgoing = number(row.output_tokens);
      if (incoming === undefined || outgoing === undefined) throw new UsageError("OpenAI returned an unsupported token usage format.");
      input += incoming; output += outgoing;
    }
    metrics.push(...metric("Text generation input", input, "tokens"), ...metric("Text generation output", output, "tokens"));
  }
  if (!metrics.length) throw new UsageError("OpenAI usage and cost reports are unavailable. Check Admin key permissions.");
  return { ...card, state: costs.status === "fulfilled" && tokens.status === "fulfilled" ? "ok" : "partial", metrics,
    detail: `${process.env.OPENAI_PROJECT_ID ? "Selected project" : "Entire organization"}, UTC calendar month. Costs can lag; text-token usage does not cover every product. Prepaid account balance is not supplied here.${costs.status === "rejected" || tokens.status === "rejected" ? " One report is unavailable; check reporting permissions." : ""}` };
}

async function cloudflare(card: ProviderUsage, signal: AbortSignal, now: Date): Promise<ProviderUsage> {
  const key = process.env.CLOUDFLARE_ANALYTICS_TOKEN || process.env.CLOUDFLARE_API_TOKEN;
  const account = process.env.CLOUDFLARE_ACCOUNT_ID;
  if (!key || !account) return missing(card, "Set CLOUDFLARE_ACCOUNT_ID and a Cloudflare Analytics read token. An inference-only token may lack reporting access.");
  if (!/^[a-f0-9]{32}$/i.test(account)) throw new UsageError("CLOUDFLARE_ACCOUNT_ID must be a 32-character account ID.");
  const start = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate())).toISOString();
  const data = await json("https://api.cloudflare.com/client/v4/graphql", { method: "POST", headers: { ...bearer(key), "Content-Type": "application/json" }, body: JSON.stringify({
    query: `query Usage($account: String!, $start: Time!, $end: Time!) { viewer { accounts(filter: {accountTag: $account}) { aiInferenceAdaptiveGroups(limit: 1, filter: {datetime_geq: $start, datetime_lt: $end}) { count sum { totalNeurons totalInputTokens totalOutputTokens } } } } }`,
    variables: { account, start, end: now.toISOString() },
  }) }, signal);
  if (array(data.errors).length) throw new UsageError("Cloudflare analytics query unavailable. Check Account Analytics read access, dataset availability and account plan. No balance was inferred.");
  const accounts = array(object(object(data.data).viewer).accounts);
  if (!accounts.length) throw new UsageError("Cloudflare did not return the selected account.");
  const groups = array(object(accounts[0]).aiInferenceAdaptiveGroups);
  if (!groups.length) return { ...card, state: "no_data", detail: "No Workers AI analytics rows for today UTC. This is not a confirmed zero account balance." };
  const group = object(groups[0]), sum = object(group.sum);
  const metrics = [...metric("Workers AI neurons used", sum.totalNeurons, "neurons"), ...metric("Workers AI requests", group.count, "requests"), ...metric("Input tokens", sum.totalInputTokens, "tokens"), ...metric("Output tokens", sum.totalOutputTokens, "tokens")];
  const allowance = number(process.env.CLOUDFLARE_DAILY_NEURON_ALLOWANCE);
  const used = number(sum.totalNeurons);
  if (allowance !== undefined && allowance > 0 && used !== undefined) metrics.push(...metric("Configured daily allowance", allowance, "neurons", "estimated"), ...metric("Allowance remaining estimate", Math.max(0, allowance - used), "neurons", "estimated"));
  return { ...card, state: metrics.length ? "ok" : "no_data", metrics,
    detail: "Today 00:00 UTC to now, entire selected account. Adaptive analytics may be sampled/delayed. An optional configured allowance is an estimate, not a live hard-limit or currency balance." };
}

async function huggingface(card: ProviderUsage, signal: AbortSignal): Promise<ProviderUsage> {
  const key = process.env.HF_BILLING_TOKEN || process.env.HF_TOKEN;
  if (!key) return missing(card, "Set HF_BILLING_TOKEN (recommended) or HF_TOKEN with Billing: read usage and payment method status permission.");
  const org = process.env.HF_BILLING_ORGANIZATION;
  if (org && !/^[\w-]{1,96}$/.test(org)) throw new UsageError("Invalid HF billing organization name.");
  const data = await json(org ? `https://huggingface.co/api/organizations/${encodeURIComponent(org)}/billing/credits` : "https://huggingface.co/api/settings/billing/credits", { headers: bearer(key) }, signal);
  const metrics = [...metric("Total credits remaining", data.balanceUsd, "USD")];
  const balances = array(data.balances).map(object);
  for (const type of ["included", "purchased", "granted"]) {
    const rows = balances.filter((row) => row.type === type);
    if (rows.length && rows.every((row) => number(row.balanceUsd) !== undefined)) metrics.push(...metric(`${type} credits`, rows.reduce((sum, row) => sum + number(row.balanceUsd)!, 0), "USD"));
  }
  return { ...card, state: metrics.length ? "ok" : "no_data", metrics, detail: `${org ? "Selected organization" : "Authenticated user"} Hub compute credits across products, not just inference. Billing mode: ${data.billingMode === "prepaid" || data.billingMode === "postpaid" ? data.billingMode : "not supplied"}. Credit expiries and marketplace billing can affect spendability.` };
}

async function gemini(card: ProviderUsage, signal: AbortSignal, now: Date): Promise<ProviderUsage> {
  const project = process.env.GOOGLE_MONITORING_PROJECT_ID;
  const credential = process.env.GOOGLE_MONITORING_SERVICE_ACCOUNT_JSON;
  if (!project || !credential) return missing(card, "GEMINI_API_KEY cannot read project usage. Set GOOGLE_MONITORING_PROJECT_ID and GOOGLE_MONITORING_SERVICE_ACCOUNT_JSON with Monitoring Viewer access.");
  if (!/^[a-zA-Z0-9:._-]{1,128}$/.test(project)) throw new UsageError("Invalid Google Monitoring project ID.");
  let service: ObjectData;
  try { service = object(JSON.parse(credential)); } catch { throw new UsageError("Google Monitoring service account JSON is invalid."); }
  if (typeof service.client_email !== "string" || typeof service.private_key !== "string") throw new UsageError("Google Monitoring service account needs client_email and private_key.");
  const seconds = Math.floor(now.getTime() / 1000);
  const encoded = (value: unknown) => Buffer.from(JSON.stringify(value)).toString("base64url");
  const unsigned = `${encoded({ alg: "RS256", typ: "JWT" })}.${encoded({ iss: service.client_email, scope: "https://www.googleapis.com/auth/monitoring.read", aud: "https://oauth2.googleapis.com/token", iat: seconds, exp: seconds + 3600 })}`;
  let signature: string;
  try { signature = createSign("RSA-SHA256").update(unsigned).sign(service.private_key, "base64url"); } catch { throw new UsageError("Google Monitoring private key is invalid."); }
  const token = await json("https://oauth2.googleapis.com/token", { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer", assertion: `${unsigned}.${signature}` }) }, signal);
  if (typeof token.access_token !== "string") throw new UsageError("Monitoring authorization did not return an access token.");
  const params = new URLSearchParams({
    filter: 'metric.type="serviceruntime.googleapis.com/api/request_count" AND resource.type="consumed_api" AND resource.labels.service="generativelanguage.googleapis.com"',
    "interval.startTime": new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1)).toISOString(), "interval.endTime": now.toISOString(),
    "aggregation.alignmentPeriod": "86400s", "aggregation.perSeriesAligner": "ALIGN_SUM", "aggregation.crossSeriesReducer": "REDUCE_SUM", view: "FULL", pageSize: "1000",
  });
  let requests = 0, observed = false;
  for (let page = 0; page < 5; page++) {
    const data = await json(`https://monitoring.googleapis.com/v3/projects/${encodeURIComponent(project)}/timeSeries?${params}`, { headers: bearer(token.access_token) }, signal);
    for (const series of array(data.timeSeries)) for (const point of array(object(series).points)) {
      const value = number(object(object(point).value).int64Value);
      if (value !== undefined) { requests += value; observed = true; }
    }
    if (!data.nextPageToken) return { ...card, state: observed ? "ok" : "no_data", metrics: observed ? metric("Gemini API completed requests", requests, "requests") : [], detail: "UTC calendar month; all Gemini Developer API calls in the selected Google Cloud project (including failures). Monitoring can lag and some APIs may not emit these metrics. This is not token usage, remaining quota or billing credit." };
    if (typeof data.nextPageToken !== "string") break;
    params.set("pageToken", data.nextPageToken);
  }
  throw new UsageError("Google Monitoring results were truncated; no usage total was inferred.");
}

const definitions: ProviderUsage[] = [
  { id: "elevenlabs", name: "ElevenLabs", state: "not_configured", metrics: [], detail: "", period: "Current subscription period", dashboardUrl: "https://elevenlabs.io/app/subscription", setup: ["ELEVENLABS_PAID_API_KEY"] },
  { id: "pollinations", name: "Pollinations", state: "not_configured", metrics: [], detail: "", period: "Current visible balance", dashboardUrl: "https://enter.pollinations.ai/", setup: ["POLLINATIONS_API_KEY"] },
  { id: "openai", name: "OpenAI", state: "not_configured", metrics: [], detail: "", period: "Month to date · UTC", dashboardUrl: "https://platform.openai.com/usage", setup: ["OPENAI_ADMIN_KEY", "OPENAI_PROJECT_ID (optional)", "OPENAI_MONTHLY_BUDGET_USD (optional estimate)"] },
  { id: "cloudflare", name: "Cloudflare Workers AI", state: "not_configured", metrics: [], detail: "", period: "Today · UTC", dashboardUrl: "https://dash.cloudflare.com/", setup: ["CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_ANALYTICS_TOKEN (or CLOUDFLARE_API_TOKEN)", "CLOUDFLARE_DAILY_NEURON_ALLOWANCE (optional estimate)"] },
  { id: "gemini", name: "Gemini", state: "not_configured", metrics: [], detail: "", period: "Month to date · UTC", dashboardUrl: "https://aistudio.google.com/usage", setup: ["GOOGLE_MONITORING_PROJECT_ID", "GOOGLE_MONITORING_SERVICE_ACCOUNT_JSON"] },
  { id: "huggingface", name: "Hugging Face", state: "not_configured", metrics: [], detail: "", period: "Current Hub compute credits", dashboardUrl: "https://huggingface.co/settings/billing", setup: ["HF_BILLING_TOKEN (or HF_TOKEN)", "HF_BILLING_ORGANIZATION (optional)"] },
];

export async function providerUsage(now = new Date()): Promise<ProviderUsage[]> {
  return Promise.all(definitions.map(async (definition) => {
    const card = { ...definition, metrics: [] };
    const signal = AbortSignal.timeout(20_000);
    try {
      if (card.id === "elevenlabs" || card.id === "pollinations") return await basic(card, signal);
      if (card.id === "openai") return await openai(card, signal, now);
      if (card.id === "cloudflare") return await cloudflare(card, signal, now);
      if (card.id === "huggingface") return await huggingface(card, signal);
      return await gemini(card, signal, now);
    } catch (error) {
      return { ...card, state: "unavailable" as const, detail: error instanceof UsageError ? error.message : "Provider reporting is temporarily unavailable or timed out. Retry later; no balance was inferred." };
    }
  }));
}
