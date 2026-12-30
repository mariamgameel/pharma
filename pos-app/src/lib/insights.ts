import { callErp, SyncConfig } from "./sync";

interface Named { id: string; name_ar: string; name_en: string; draft?: string | null }
export type Insight =
  | (Named & { kind: "reorder"; days_left: number; packs: number; packs_low: number; packs_high: number; cover_days: number; error_pct: number | null })
  | (Named & { kind: "expiry"; batch_no: string; days: number; units: number; value: number; rate_known: boolean; to_warehouse: string | null })
  | (Named & { kind: "pair"; other_ar: string; other_en: string; share_pct: number; together: number; baskets: number });

export interface InsightsAnswer {
  as_of: string;
  history_days: number;
  needed_days: number;
  cards: Insight[];
}

/** Null when the back office can't be reached or refuses; the caller keeps the last copy. */
export async function fetchInsights(config: SyncConfig): Promise<InsightsAnswer | null> {
  const { data } = await callErp(config, "insights.get_insights", { pos_profile: config.posProfile });
  return Array.isArray(data?.cards) ? data : null;
}

export async function createInsightDraft(
  config: SyncConfig,
  id: string
): Promise<{ status?: "created" | "exists" | "not_needed"; draft?: string; reason?: string }> {
  const { data, reason } = await callErp(config, "insights.create_draft", { pos_profile: config.posProfile, insight_id: id });
  return data || { reason };
}

/** A dismissed card stays hidden for that day only, so a real shortage comes back tomorrow. */
export function visibleInsights(answer: InsightsAnswer | null, dismissed: Record<string, string>, today: string): Insight[] {
  return (answer?.cards || []).filter((c) => dismissed[c.id] !== today);
}
