// What the cell editor asks of whatever knows about formulas (kept out of the grid so the grid stays generic).

export interface AssistSuggestion {
  id: string;
  /** The name shown beside the id (empty when the function has no documented name yet) */
  name: string;
  summary: string;
}

export interface AssistHint {
  /** The call is shown as before + active + after, with the argument being typed in the middle (bold) */
  before: string;
  active: string;
  after: string;
}

export interface FormulaAssist {
  suggest: (draft: string, caret: number) => AssistSuggestion[];
  hint: (draft: string, caret: number) => AssistHint | null;
  /** The text and caret after the suggestion `id` replaces the word being typed */
  complete: (draft: string, caret: number, id: string) => { text: string; caret: number };
}
