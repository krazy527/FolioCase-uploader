export type Quota = { remaining?: number; used?: number; limit?: number; tier?: string; quest?: number; paid?: number; unit: string };

function amount(value: unknown): number | undefined {
  if (typeof value !== "number" && (typeof value !== "string" || !value.trim())) return undefined;
  const number = Number(value);
  return Number.isFinite(number) ? number : undefined;
}

// Allow-list display fields; provider responses may contain private key/account metadata.
export function quotaSummary(provider: "elevenLabs" | "pollinations", raw: Record<string, unknown>): Quota {
  const used = amount(raw.character_count ?? raw.character_count_used ?? raw.credits_used);
  const limit = amount(raw.character_limit ?? raw.character_count_limit ?? raw.limit);
  const remaining = amount(raw.balance ?? raw.remaining ?? raw.credits);
  const tier = raw.tier ?? raw.plan ?? raw.subscription_tier;
  const account = raw.accountBalance && typeof raw.accountBalance === "object" ? raw.accountBalance as Record<string, unknown> : {};
  return {
    unit: provider === "elevenLabs" ? "characters" : "USD balance (visible to this key)",
    ...(provider === "pollinations" && amount(account.tier) !== undefined ? { quest: amount(account.tier) } : {}),
    ...(provider === "pollinations" && amount(account.paid) !== undefined ? { paid: amount(account.paid) } : {}),
    ...(used !== undefined ? { used } : {}),
    ...(limit !== undefined ? { limit } : {}),
    ...(remaining !== undefined ? { remaining } : used !== undefined && limit !== undefined ? { remaining: Math.max(0, limit - used) } : {}),
    ...(typeof tier === "string" ? { tier } : {}),
  };
}

export function quotaDetail(data: Quota | undefined, state: string | undefined) {
  if (state === "not_configured") return "Optional API key not configured";
  if (state !== "ok" || !data) return state === "unavailable" ? "Provider not reachable" : "Checking balance";
  const parts = [data.remaining !== undefined ? `${data.remaining.toLocaleString()} ${data.unit} remaining` : "Connected · balance not supplied"];
  if (data.used !== undefined && data.limit !== undefined) parts.push(`${data.used.toLocaleString()} / ${data.limit.toLocaleString()} used`);
  if (data.tier) parts.push(data.tier);
  if (data.quest !== undefined) parts.push(`Quest: $${data.quest.toLocaleString()}`);
  if (data.paid !== undefined) parts.push(`Paid: $${data.paid.toLocaleString()}`);
  return parts.join(" · ");
}
