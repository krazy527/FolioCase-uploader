/** Shared shape and limits of an auto-split part plan (safe for client components). */
export const partCounts = [2, 3] as const;
export const partLimits = { title: 100, arc_question: 200, final_payoff: 300, summary: 500, plants: 300, ends_on: 200 } as const;
export type PlannedPart = { part: number; title: string; summary: string; plants: string; ends_on: string };
export type PartPlan = { title: string; arc_question: string; final_payoff: string; parts: PlannedPart[] };
