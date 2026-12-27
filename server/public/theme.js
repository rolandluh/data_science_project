// Same light / dark choice as the other pages; loaded first so the page does not flash
try {
  const theme = localStorage.getItem("evp.theme");
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
} catch { /* storage blocked: follow the system setting */ }
