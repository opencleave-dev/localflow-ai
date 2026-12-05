/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "sans-serif"],
        mono: ["JetBrains Mono", "IBM Plex Mono", "ui-monospace", "monospace"],
      },
      colors: {
        obsidian: {
          950: "#070B10",
          900: "#0D131B",
          850: "#121A24",
          800: "#17212E",
          700: "#223042",
        },
      },
    },
  },
  plugins: [],
};
