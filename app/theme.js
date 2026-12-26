// Apply the stored theme before the first paint (avoids a light flash in dark mode). A file of its own, because the
// hosted site blocks scripts that are written into the page (Content-Security-Policy, deploy/Caddyfile)
try {
  const theme = localStorage.getItem("evp.theme");
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
} catch { /* storage blocked: follow the system setting */ }
