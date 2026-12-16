/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: ["class"],
  theme: {
    extend: {
      colors: {
        bg: "rgb(var(--bg) / <alpha-value>)",
        surface: "rgb(var(--surface) / <alpha-value>)",
        sunken: "rgb(var(--sunken) / <alpha-value>)",
        line: "rgb(var(--line) / <alpha-value>)",
        ink: "rgb(var(--ink) / <alpha-value>)",
        muted: "rgb(var(--muted) / <alpha-value>)",
        forest: "rgb(var(--forest) / <alpha-value>)",
        sage: "rgb(var(--sage) / <alpha-value>)",
        sand: "rgb(var(--sand) / <alpha-value>)",
        danger: "rgb(var(--danger) / <alpha-value>)",
        warn: "rgb(var(--warn) / <alpha-value>)",
        info: "rgb(var(--info) / <alpha-value>)",
        ok: "rgb(var(--ok) / <alpha-value>)",
      },
      fontFamily: { sans: ["Inter", "Segoe UI", "system-ui", "sans-serif"] },
      // 1.10 étape 4 : échelle typographique nommée sous text-xs (12 px) — mêmes tailles qu'avant (valeurs « text-[10px] »,
      // « text-[11px] » remplacées), aucune hauteur de ligne imposée. Plus petite taille de texte courant : 10 px.
      // 1.12 : « title » = titre de page (28/34, approche resserrée), remplace les « text-[28px] » écrits à la main.
      fontSize: { micro: "10px", mini: "11px", title: ["28px", { lineHeight: "34px", letterSpacing: "-0.02em" }] },
      // 1.12 (style suisse) : une seule échelle de rayons, serrée — 3 / 4 / 6 px (était lg 8, xl 14 px).
      borderRadius: { md: "3px", lg: "4px", xl: "6px" },
      // 1.12 : plus d'ombre sur les cartes ; une seule élévation, faible, réservée à ce qui flotte (menus, panneaux, palette).
      boxShadow: { pop: "0 10px 28px -14px rgb(0 0 0 / 0.22), 0 1px 2px rgb(0 0 0 / 0.05)" },
    },
  },
  safelist: [
    { pattern: /^(bg|text|border)-(ok|danger|warn|info|muted|forest|sage)(\/(10|12|15|20|30))?$/ },
  ],
  plugins: [],
};
