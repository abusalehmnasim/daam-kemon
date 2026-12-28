/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        // Hind Siliguri renders Bengali conjuncts + Latin from one family.
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        // Anek Bangla — warm, brand-forward display type for the wordmark only.
        display: ["var(--font-display)", "var(--font-sans)", "sans-serif"],
      },
      colors: {
        paper: "#F6F5F0", // warm near-white daylight background
        card: "#FFFFFF", // crisp white photo & comparison surface
        ink: "#15181B", // primary text — high contrast
        muted: "#525860", // secondary text — readable
        faint: "#7A818A", // tertiary metadata
        line: "#E5E3DC", // hairline borders
        "line-strong": "#CFCBC0", // hover/strong borders
        // BRAND — warm terracotta. Logo, CTAs, focus, brand accents ONLY.
        brand: {
          DEFAULT: "#C84B28",
          bright: "#DE5A34",
          dark: "#A33B1E",
          weak: "#FDF1EC",
        },
        // SAVINGS — emerald green. Reserved for lowest price / savings signals.
        save: {
          DEFAULT: "#0E7C59",
          bright: "#12936A",
          dark: "#0A5E44",
          weak: "#E7F5EE",
        },
        // ERROR — crimson, distinct from terracotta brand.
        error: {
          DEFAULT: "#C0362C",
          weak: "#FDECEA",
        },
        // WARNING — amber, for stale/caution states.
        warn: {
          DEFAULT: "#B77410",
          weak: "#FBF1DF",
        },
      },
      borderRadius: {
        card: "12px",
      },
      boxShadow: {
        soft: "0 1px 2px rgba(26,27,29,.06), 0 2px 8px rgba(26,27,29,.05)",
      },
    },
  },
  plugins: [],
};
