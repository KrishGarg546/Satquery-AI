import type { Config } from "tailwindcss";

// Palette: a deep survey-chart blue-slate with a contour-line amber accent.
// Data colours (vegetation / water / built-up / bare) are semantic and reused across charts and overlays.
const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        basin: "#0E1B26",
        panel: "#132431",
        raised: "#1A3040",
        line: "#27404F",
        ink: "#DCE7ED",
        mute: "#8DA3B1",
        contour: "#E0B25E",
        contourdim: "#B38D45",
        veg: "#78A86B",
        water: "#4F93C9",
        built: "#C48A5E",
        bare: "#A99B84",
        danger: "#E07A6E",
        ok: "#7DBE8A",
      },
      fontFamily: {
        sans: ['"IBM Plex Sans"', "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ['"IBM Plex Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      borderRadius: { DEFAULT: "6px" },
    },
  },
  plugins: [],
};
export default config;
