export type ThemeId = "recall" | "notebook" | "signal";

/** What people see until they pick a theme. */
export const DEFAULT_THEME: ThemeId = "signal";

export const THEMES: { id: ThemeId; name: string; blurb: string; swatch: [string, string, string] }[] = [
  { id: "signal", name: "Signal", blurb: "Amber terminal, all mono. The default.", swatch: ["#050505", "#FFB000", "#7CF0FF"] },
  { id: "recall", name: "Recall", blurb: "Ink and lime.", swatch: ["#0B0E14", "#C6F432", "#9DB4FF"] },
  { id: "notebook", name: "Notebook", blurb: "Paper, serif and side notes.", swatch: ["#F6F1E7", "#1F4D3A", "#B4471A"] },
];

export const THEME_KEY = "recolly-theme";

export function isThemeId(v: unknown): v is ThemeId {
  return v === "recall" || v === "notebook" || v === "signal";
}

/**
 * Runs before React loads so the saved theme paints first (no flash).
 * Older saves of "light"/"dark" map to Notebook/Recall.
 */
export const themeBootScript = `(function(){try{var t=localStorage.getItem("${THEME_KEY}");if(t==="light")t="notebook";if(t==="dark")t="recall";if(t==="recall"||t==="notebook"||t==="signal")document.documentElement.dataset.theme=t;}catch(e){}})();`;
