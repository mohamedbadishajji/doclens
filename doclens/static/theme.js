// Runs before the page is drawn, so light mode does not flash dark first.
try { if (localStorage.getItem("theme") === "light") document.documentElement.classList.add("light"); } catch { /* storage can be blocked */ }
