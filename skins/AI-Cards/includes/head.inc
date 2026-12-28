## Shared <head> bits (no <head> tag itself) so templates stay consistent.
#errorCatcher Echo
#encoding UTF-8
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<link rel="icon" type="image/png" href="favicon.ico">
<link rel="stylesheet" href="css/AI-Cards.css?v=$Extras.version">
<script>
  (function () {
    try {
      var saved = localStorage.getItem('ai_cards_theme');
      var choice = (saved === 'light' || saved === 'dark' || saved === 'auto') ? saved : '$Extras.theme_default';
      if (choice !== 'light' && choice !== 'dark' && choice !== 'auto') { choice = 'auto'; }
      var dark = choice === 'dark' || (choice === 'auto' && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
      document.documentElement.className = dark ? 'theme-dark' : 'theme-light';
      document.documentElement.setAttribute('data-theme-choice', choice);
    } catch (e) {
      var prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
      document.documentElement.className = prefersDark ? 'theme-dark' : 'theme-light';
      document.documentElement.setAttribute('data-theme-choice', 'auto');
    }
  }());
</script>
