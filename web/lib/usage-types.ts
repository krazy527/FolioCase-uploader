export type ProviderId = "elevenlabs" | "pollinations" | "openai" | "cloudflare" | "gemini" | "huggingface";
export type UsageMetric = { label: string; value: number; unit: string; basis: "reported" | "estimated" };
export type ProviderUsage = {
  id: ProviderId; name: string; state: "ok" | "partial" | "not_configured" | "unavailable" | "no_data";
  detail: string; metrics: UsageMetric[]; period: string; dashboardUrl: string; setup: string[];
};
export type UsageResponse = { fetchedAt: string; providers: ProviderUsage[] };
