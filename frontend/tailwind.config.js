/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ocean: { 950: "#06263a", 900: "#0a3350", 800: "#0b4f6c", 700: "#0e6386", 600: "#127aa3" },
        teal: { 500: "#20a39e", 400: "#3bbfb9", 100: "#d8f3f1", 50: "#eefaf9" },
      },
      fontFamily: { sans: ["Inter", "Segoe UI", "system-ui", "-apple-system", "Roboto", "sans-serif"] },
      boxShadow: { card: "0 1px 2px rgba(10,51,80,0.06), 0 4px 16px rgba(10,51,80,0.05)" },
    },
  },
  plugins: [],
};
