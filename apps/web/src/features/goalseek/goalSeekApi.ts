import { api } from "@/api/client";

export interface Cell0 { r: number; c: number }
export interface GoalSeekResult { found: boolean; value: number; result: number; iterations: number }

/** Ask the server which number in `changing` makes the formula in `target` give `goal`. Changes nothing in the sheet. */
export const goalSeek = (wb: string, sheetId: string, target: Cell0, goal: number, changing: Cell0) =>
  api.post<GoalSeekResult>(`/workbooks/${wb}/goal-seek`, { sheet_id: sheetId, target, goal, changing });
