// Apply the saved Thoth theme before first paint (external script so CSP stays 'self').
(() => {
  "use strict";
  const THEMES = ["thoth", "high-speed", "rust", "high-speed-v2"];
  const COLORS = {
    thoth: "#0B1B2E",
    "high-speed": "#070C0B",
    rust: "#F6F0E3",
    "high-speed-v2": "#070C0B",
  };
  const SKINS = { "high-speed-v2": "high-speed" };
  let theme = "thoth";
  try {
    const saved = localStorage.getItem("thoth.theme");
    if (THEMES.includes(saved)) theme = saved;
  } catch (_) { /* storage unavailable */ }
  document.documentElement.setAttribute("data-theme", theme);
  document.documentElement.setAttribute("data-theme-skin", SKINS[theme] || theme);
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", COLORS[theme] || COLORS.thoth);
})();
