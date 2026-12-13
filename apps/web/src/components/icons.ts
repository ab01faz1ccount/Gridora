// Stroke icons (24x24 grid) for the round feature buttons; path data only.
export const ICONS = {
  history: "M3 12a9 9 0 1 0 3-6.7M3 4v5h5M12 7v5l3 2",
  find: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM21 21l-5-5",
  filter: "M3 5h18l-7 8v6l-4-2v-4z",
  freeze: "M12 2v20M4.5 7l15 10M19.5 7l-15 10",
  structure: "M3 4h18v16H3zM3 10h18M9 4v16",
  tables: "M3 5h18v14H3zM3 10h18M3 15h18M9 5v14M15 5v14",
  charts: "M4 20V10M10 20V4M16 20v-8M22 20H2",
  tools: "M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.2-.5-.5-2.2z",
  export: "M12 3v12M7 10l5 5 5-5M4 20h16",
  report: "M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h7",
  validation: "M5 8h14M5 8l3-3M5 8l3 3M19 16H5m14 0-3-3m3 3-3 3",
  condformat: "M4 4h7v7H4zM13 13h7v7h-7zM13 4h7v7h-7z",
  explain: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 1-1 1.7M12 17h.01",
  health: "M12 21s-8-5.2-8-11a4.5 4.5 0 0 1 8-2.8A4.5 4.5 0 0 1 20 10c0 5.8-8 11-8 11zM7 12h3l1.5-3 2 5 1.5-2H17",
  home: "M3 11l9-8 9 8M5 10v10h5v-6h4v6h5V10",
  menu: "M4 7h16M4 12h16M4 17h16",
  close: "M6 6l12 12M18 6L6 18",
  undo: "M9 14 4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3",
  redo: "M15 14l5-5-5-5M20 9H10a6 6 0 0 0 0 12h3",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM21 21l-5-5",
} as const;
export type IconName = keyof typeof ICONS;
