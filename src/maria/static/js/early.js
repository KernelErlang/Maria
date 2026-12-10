// Runs before the first paint (a classic script, so the strict CSP still holds): wear the theme she wore last,
// so the hall never flashes the wrong colours while the rest of her wakes.
(function () {
  try {
    var theme = localStorage.getItem('maria:theme');
    if (theme && /^[a-z]+$/.test(theme)) document.documentElement.setAttribute('data-theme', theme);
  } catch (e) { /* storage refused: the default theme it is */ }
})();
