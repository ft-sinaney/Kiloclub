/** Palette and type taken from the CoGrade project deck. */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: { DEFAULT: "#12251D", 800: "#1B3328", 700: "#27463A", 600: "#3A5C4D" },
        cream: { DEFAULT: "#F5F0E5", 50: "#FAF7F0", 100: "#EFE8D8", 200: "#E4DAC3", 300: "#D3C7AA" },
        gold: { DEFAULT: "#B58A43", 300: "#D9B877", 600: "#97722F", 700: "#7A5B24" },
        ok: "#2F6B4F",
        warn: "#A8641A",
        bad: "#A33A2E",
      },
      fontFamily: {
        serif: ['"Cormorant Garamond"', "Georgia", "serif"],
        sans: ['"DM Sans"', "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};
