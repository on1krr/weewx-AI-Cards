/* WeeWX AI-Cards skin - theme handling and small UI helpers.
   No external dependencies. */
(function () {
  'use strict';

  var STORAGE_KEY = 'ai_cards_theme';

  function getSavedChoice() {
    try {
      var saved = localStorage.getItem(STORAGE_KEY);
      if (saved === 'light' || saved === 'dark' || saved === 'auto') return saved;
    } catch (e) {}
    return document.documentElement.getAttribute('data-theme-choice') || 'auto';
  }

  function systemPrefersDark() {
    return !!(window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
  }

  function applyTheme(choice, persist) {
    if (choice !== 'light' && choice !== 'dark' && choice !== 'auto') choice = 'auto';
    var dark = choice === 'dark' || (choice === 'auto' && systemPrefersDark());
    document.documentElement.className = dark ? 'theme-dark' : 'theme-light';
    document.documentElement.setAttribute('data-theme-choice', choice);

    var buttons = document.querySelectorAll('[data-theme-choice]');
    for (var i = 0; i < buttons.length; i++) {
      var btn = buttons[i];
      if (btn.tagName === 'BUTTON') {
        var isActive = btn.getAttribute('data-theme-choice') === choice;
        btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
      }
    }

    if (persist) {
      try { localStorage.setItem(STORAGE_KEY, choice); } catch (e) {}
    }
  }

  function initTheme() {
    var choice = getSavedChoice();
    applyTheme(choice, false);

    var buttons = document.querySelectorAll('button[data-theme-choice]');
    for (var i = 0; i < buttons.length; i++) {
      buttons[i].addEventListener('click', function () {
        applyTheme(this.getAttribute('data-theme-choice'), true);
      });
    }

    if (window.matchMedia) {
      var mq = window.matchMedia('(prefers-color-scheme: dark)');
      var handler = function () {
        if (getSavedChoice() === 'auto') applyTheme('auto', false);
      };
      if (mq.addEventListener) mq.addEventListener('change', handler);
      else if (mq.addListener) mq.addListener(handler);
    }
  }

  // Hourly trend range tabs (forecast_hourly.html)
  function initTrendTabs() {
    var tabs = document.querySelectorAll('.trend-tab[data-trend-view]');
    var panels = document.querySelectorAll('[data-trend-panel]');
    if (!tabs.length || !panels.length) return;

    function activate(view) {
      for (var i = 0; i < tabs.length; i++) {
        var t = tabs[i];
        var on = t.getAttribute('data-trend-view') === view;
        t.classList.toggle('is-active', on);
        t.setAttribute('aria-selected', on ? 'true' : 'false');
      }
      for (var j = 0; j < panels.length; j++) {
        var p = panels[j];
        p.classList.toggle('is-active', p.getAttribute('data-trend-panel') === view);
      }
    }

    for (var k = 0; k < tabs.length; k++) {
      (function (btn) {
        btn.addEventListener('click', function () {
          activate(btn.getAttribute('data-trend-view'));
        });
      })(tabs[k]);
    }
  }

  // Hourly forecast day tabs (forecast_hourly.html)
  function initDayTabs() {
    var tabs = document.querySelectorAll('.day-tab[data-day]');
    var panes = document.querySelectorAll('.day-pane[data-day]');
    if (!tabs.length || !panes.length) return;

    function activate(key) {
      for (var i = 0; i < tabs.length; i++) {
        var on = tabs[i].getAttribute('data-day') === key;
        tabs[i].classList.toggle('is-active', on);
        tabs[i].setAttribute('aria-selected', on ? 'true' : 'false');
      }
      for (var j = 0; j < panes.length; j++) {
        panes[j].classList.toggle('is-active', panes[j].getAttribute('data-day') === key);
      }
    }

    for (var k = 0; k < tabs.length; k++) {
      (function (btn) {
        btn.addEventListener('click', function () {
          activate(btn.getAttribute('data-day'));
        });
      })(tabs[k]);
    }
  }

  // Statistics timespan tabs (statistics.html)
  function initStatTabs() {
    var tabs = document.querySelectorAll('.stat-tab[data-stat-view]');
    var panes = document.querySelectorAll('.stat-pane[data-stat-pane]');
    if (!tabs.length || !panes.length) return;

    function activate(view) {
      for (var i = 0; i < tabs.length; i++) {
        var on = tabs[i].getAttribute('data-stat-view') === view;
        tabs[i].classList.toggle('is-active', on);
        tabs[i].setAttribute('aria-selected', on ? 'true' : 'false');
      }
      for (var j = 0; j < panes.length; j++) {
        panes[j].classList.toggle('is-active', panes[j].getAttribute('data-stat-pane') === view);
      }
    }

    for (var k = 0; k < tabs.length; k++) {
      (function (btn) {
        btn.addEventListener('click', function () {
          activate(btn.getAttribute('data-stat-view'));
        });
      })(tabs[k]);
    }
  }

  function init() {
    initTheme();
    initTrendTabs();
    initDayTabs();
    initStatTabs();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
