/* AI-Cards celestial pages: original SVG charts and countdowns.
 * Reads the JSON blob emitted by $ai_cards.celestial_json().
 * No external libraries; uses the same CSS custom properties as the rest of the skin.
 */
(function () {
  'use strict';

  var NS = 'http://www.w3.org/2000/svg';

  function q(sel, root) { return (root || document).querySelector(sel); }
  function qa(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }
  function num(v, digits) {
    if (v === null || v === undefined || isNaN(v)) return '—';
    return Number(v).toFixed(digits === undefined ? 1 : digits);
  }
  function svg(tag, attrs, text) {
    var n = document.createElementNS(NS, tag), k;
    for (k in attrs) {
      if (Object.prototype.hasOwnProperty.call(attrs, k) && attrs[k] !== null && attrs[k] !== undefined) {
        n.setAttribute(k, String(attrs[k]));
      }
    }
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }
  function dur(secs) {
    if (secs === null || secs === undefined || isNaN(secs)) return '—';
    var t = Math.max(0, Math.round(Number(secs)));
    var d = Math.floor(t / 86400); t -= d * 86400;
    var h = Math.floor(t / 3600); t -= h * 3600;
    var m = Math.floor(t / 60);
    if (d) return d + 'd ' + h + 'h';
    if (h) return h + 'h ' + m + 'm';
    if (m) return m + 'm';
    return Math.max(0, Math.round(Number(secs))) + 's';
  }
  function compass(deg) {
    if (deg === null || deg === undefined || isNaN(deg)) return '—';
    var dirs = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE',
                'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'];
    return dirs[Math.round(((Number(deg) % 360) + 360) % 360 / 22.5) % 16];
  }
  function table(headers, rows, cls) {
    var t = document.createElement('table');
    t.className = 'obs-table cel-table' + (cls ? ' ' + cls : '');
    var thead = document.createElement('thead'), tr = document.createElement('tr'), i, j;
    for (i = 0; i < headers.length; i++) {
      var th = document.createElement('th'); th.textContent = headers[i]; tr.appendChild(th);
    }
    thead.appendChild(tr); t.appendChild(thead);
    var tbody = document.createElement('tbody');
    for (i = 0; i < rows.length; i++) {
      tr = document.createElement('tr');
      for (j = 0; j < rows[i].length; j++) {
        var td = document.createElement('td');
        td.innerHTML = rows[i][j];
        tr.appendChild(td);
      }
      tbody.appendChild(tr);
    }
    t.appendChild(tbody);
    return t;
  }
  function put(selector, content) {
    var node = q(selector);
    if (node) node.innerHTML = content;
  }
  function readoutBind(svgNode, readoutNode) {
    if (!svgNode || !readoutNode) return;
    function show(e) {
      var target = e.target;
      while (target && target !== svgNode && !target.getAttribute('data-tip')) target = target.parentNode;
      if (target && target.getAttribute('data-tip')) {
        readoutNode.innerHTML = target.getAttribute('data-tip');
      }
    }
    function clear() { readoutNode.innerHTML = '<span class="muted">Hover or tap a mark for details</span>'; }
    svgNode.addEventListener('mousemove', show);
    svgNode.addEventListener('touchstart', show, {passive: true});
    svgNode.addEventListener('mouseleave', clear);
    svgNode.addEventListener('touchend', clear);
  }
  function phaseDisc(cx, cy, r, frac, waxing, tip) {
    var g = svg('g', {'data-tip': tip || ''});
    g.appendChild(svg('circle', {cx: cx, cy: cy, r: r, fill: 'var(--cel-disc-dark)',
                                 stroke: 'var(--cel-disc-edge)', 'stroke-width': 1}));
    var f = Math.max(0, Math.min(1, Number(frac) || 0));
    if (f > 0.001 && f < 0.999) {
      var rx = r * Math.abs(1 - 2 * f);
      var outer = waxing ? 1 : 0;
      var inner = (f < 0.5) ? (1 - outer) : outer;
      var d = 'M ' + cx + ' ' + (cy - r) +
              ' A ' + r + ' ' + r + ' 0 0 ' + outer + ' ' + cx + ' ' + (cy + r) +
              ' A ' + rx.toFixed(2) + ' ' + r + ' 0 0 ' + inner + ' ' + cx + ' ' + (cy - r) + ' Z';
      g.appendChild(svg('path', {d: d, fill: 'var(--cel-disc-lit)'}));
    } else if (f >= 0.999) {
      g.appendChild(svg('circle', {cx: cx, cy: cy, r: r, fill: 'var(--cel-disc-lit)'}));
    }
    return g;
  }

  // --- Countdown chips ----------------------------------------------------

  function initChips(chips) {
    var wrap = q('#cel-chips');
    if (!wrap || !chips || !chips.length) return;
    wrap.innerHTML = '';
    for (var i = 0; i < chips.length; i++) {
      var c = chips[i];
      var card = document.createElement('div');
      card.className = 'cel-chip cel-chip-' + (c.kind || 'event');
      card.innerHTML = '<div class="cel-chip-label">' + esc(c.label) + '</div>' +
        '<div class="cel-chip-count" data-ts="' + esc(c.ts) + '">' + esc(dur(c.ts - Date.now() / 1000)) + '</div>' +
        '<div class="cel-chip-sub">' + esc(c.sub || '') + '</div>';
      wrap.appendChild(card);
    }
    function tick() {
      var nodes = qa('.cel-chip-count', wrap), now = Date.now() / 1000;
      for (var i = 0; i < nodes.length; i++) {
        var ts = Number(nodes[i].getAttribute('data-ts'));
        nodes[i].textContent = 'in ' + dur(ts - now);
      }
    }
    tick();
    setInterval(tick, 30000);
  }

  // --- Sun & Moon today ----------------------------------------------------

    function renderSunMoon(sm) {
    var host = q('#cel-sunmoon');
    if (!host || !sm) return;
    var rise = sm.sunrise ? sm.sunrise.text : '—';
    var set = sm.sunset ? sm.sunset.text : '—';
    var moonRise = sm.moon_rise ? sm.moon_rise.text : '—';
    var moonSet = sm.moon_set ? sm.moon_set.text : '—';
    var illum = sm.moon_illum !== null && sm.moon_illum !== undefined ? num(sm.moon_illum, 0) + '% lit' : '';
    host.innerHTML =
      '<div class="cel-sunmoon-block">' +
        '<div class="cel-sunmoon-title">Sun</div>' +
        '<div class="cel-sunmoon-main">' + esc(rise) + ' <span class="muted">&rarr;</span> ' + esc(set) + '</div>' +
        '<div class="cel-sunmoon-sub">' + esc(sm.daylight || '—') + ' of daylight' +
          (sm.daylight_delta ? ' &middot; ' + esc(sm.daylight_delta) : '') + '</div>' +
        '<div class="cel-sunmoon-sub">Tomorrow: ' + esc(sm.sunrise_tomorrow || '—') + ' &rarr; ' + esc(sm.sunset_tomorrow || '—') + '</div>' +
      '</div>' +
      '<div class="cel-sunmoon-block">' +
        '<div class="cel-sunmoon-title">Moon</div>' +
        '<div class="cel-sunmoon-main">' + esc(sm.moon_phase || '—') + (illum ? ' <span class="muted">' + esc(illum) + '</span>' : '') + '</div>' +
        '<div class="cel-sunmoon-sub">Rise ' + esc(moonRise) + ' &middot; Set ' + esc(moonSet) + '</div>' +
        '<div class="cel-sunmoon-sub">Dark sky: ' + esc(sm.dark_sky || '—') + ' &rarr; ' + esc(sm.dawn || '—') + '</div>' +
      '</div>';
  }

function renderMoonToday(sm) {
    var host = q('#cel-moontoday');
    if (!host || !sm) return;
    var moonRise = sm.moon_rise ? sm.moon_rise.text : '—';
    var moonSet = sm.moon_set ? sm.moon_set.text : '—';
    var moonTransit = sm.moon_transit ? sm.moon_transit.text : '—';
    var illum = sm.moon_illum !== null && sm.moon_illum !== undefined ? num(sm.moon_illum, 0) + '% illuminated' : '';
    host.innerHTML =
      '<div class="cel-moontoday-grid">' +
        '<div class="cel-moontoday-block">' +
          '<div class="cel-moontoday-title">Phase</div>' +
          '<div class="cel-moontoday-main">' + esc(sm.moon_phase || '—') + '</div>' +
          '<div class="cel-moontoday-sub">' + esc(illum) + (sm.moon_fullness ? ' &middot; ' + esc(sm.moon_fullness) : '') + '</div>' +
        '</div>' +
        '<div class="cel-moontoday-block">' +
          '<div class="cel-moontoday-title">Transit &amp; Altitude</div>' +
          '<div class="cel-moontoday-main">' + esc(moonTransit) + '</div>' +
          '<div class="cel-moontoday-sub">Altitude ' + (sm.moon_alt !== null && sm.moon_alt !== undefined ? num(sm.moon_alt, 1) + '°' : '—') +
            (sm.moon_az !== null && sm.moon_az !== undefined ? ' &middot; ' + num(sm.moon_az, 1) + '° ' + compass(sm.moon_az) : '') + '</div>' +
        '</div>' +
        '<div class="cel-moontoday-block">' +
          '<div class="cel-moontoday-title">Moonrise</div>' +
          '<div class="cel-moontoday-main">' + esc(moonRise) + '</div>' +
          '<div class="cel-moontoday-sub">Today\'s moonrise time</div>' +
        '</div>' +
        '<div class="cel-moontoday-block">' +
          '<div class="cel-moontoday-title">Moonset</div>' +
          '<div class="cel-moontoday-main">' + esc(moonSet) + '</div>' +
          '<div class="cel-moontoday-sub">Today\'s moonset time</div>' +
        '</div>' +
      '</div>';
  }

  function renderSunToday(sm, sun) {
    var host = q('#cel-suntoday');
    if (!host || !sm) return;
    var rise = sm.sunrise ? sm.sunrise.text : '—';
    var set = sm.sunset ? sm.sunset.text : '—';
    var transit = sun && sun.transit ? sun.transit.text : '—';
    var riseAz = sun && sun.sunrise_az !== '' && sun.sunrise_az !== null && sun.sunrise_az !== undefined ? num(sun.sunrise_az, 1) + '° ' + compass(sun.sunrise_az) : '—';
    var eqTime = sun && sun.equation_of_time ? sun.equation_of_time : '—';
    var solarTime = sun && sun.solar_time ? sun.solar_time : '—';
    host.innerHTML =
      '<div class="cel-moontoday-grid">' +
        '<div class="cel-moontoday-block">' +
          '<div class="cel-moontoday-title">Sunrise &amp; Sunset</div>' +
          '<div class="cel-moontoday-main">' + esc(rise) + ' <span class="muted">&rarr;</span> ' + esc(set) + '</div>' +
          '<div class="cel-moontoday-sub">' + esc(sm.daylight || '—') + ' of daylight' +
            (sm.daylight_delta ? ' &middot; ' + esc(sm.daylight_delta) : '') + '</div>' +
        '</div>' +
        '<div class="cel-moontoday-block">' +
          '<div class="cel-moontoday-title">Solar Noon &amp; Azimuth</div>' +
          '<div class="cel-moontoday-main">' + esc(transit) + '</div>' +
          '<div class="cel-moontoday-sub">Sunrise azimuth ' + esc(riseAz) + '</div>' +
        '</div>' +
        '<div class="cel-moontoday-block">' +
          '<div class="cel-moontoday-title">Equation of Time</div>' +
          '<div class="cel-moontoday-main">' + esc(eqTime) + '</div>' +
          '<div class="cel-moontoday-sub">Sundial vs. clock difference</div>' +
        '</div>' +
        '<div class="cel-moontoday-block">' +
          '<div class="cel-moontoday-title">Solar Time</div>' +
          '<div class="cel-moontoday-main">' + esc(solarTime) + '</div>' +
          '<div class="cel-moontoday-sub">Apparent solar time now</div>' +
        '</div>' +
      '</div>';
  }

  // --- Bodies currently above the horizon ---------------------------------

  function renderBodies(bodies) {
    var host = q('#cel-bodies');
    if (!host) return;
    if (!bodies || !bodies.length) {
      host.innerHTML = '<p class="muted">Almanac body positions are unavailable.</p>';
      return;
    }
    var above = bodies.filter(function (b) { return b.up; });
    if (!above.length) {
      host.innerHTML = '<p class="muted">No Sun, Moon, planet, or configured satellite is currently above the horizon.</p>';
      return;
    }
    var rows = above.map(function (b) {
      var extra = b.kind === 'star' ? num(b.mag, 1) :
                  (b.kind === 'satellite' ? (b.sunlit ? 'Sunlit' : 'In shadow') :
                   (b.mag !== null && b.mag !== undefined ? num(b.mag, 1) : '—'));
      return [
        '<span class="cel-body-name cel-kind-' + esc(b.kind) + '">' + esc(b.name) + '</span>',
        num(b.alt, 1) + '°',
        num(b.az, 1) + '° <span class="muted">' + compass(b.az) + '</span>',
        esc(extra)
      ];
    });
    host.innerHTML = '';
    host.appendChild(table(['Body', 'Altitude', 'Azimuth', 'Magnitude / State'], rows));
  }

  function renderShower(shower) {
    var host = q('#cel-shower');
    if (!host || !shower) return;
    if (!shower.name) {
      host.innerHTML = '<p class="muted">No upcoming meteor shower peak is available.</p>';
      return;
    }
    host.innerHTML = '<div class="cel-event-list">' +
      '<div><span class="cel-event-k">Next shower</span><strong>' + esc(shower.name) + '</strong></div>' +
      '<div><span class="cel-event-k">Peak</span><span>' + esc(shower.peak || '—') + '</span></div>' +
      '<div><span class="cel-event-k">Zenithal rate</span><span>' + esc(shower.zhr || '—') + ' meteors/hr</span></div>' +
      '<div><span class="cel-event-k">Parent</span><span>' + esc(shower.parent || '—') + '</span></div>' +
      '<div><span class="cel-event-k">Radiant now</span><span>' +
        (shower.radiant_alt !== null && shower.radiant_alt !== undefined
          ? num(shower.radiant_alt, 0) + '° ' + compass(shower.radiant_az) : 'Below horizon') +
      '</span></div></div>';
  }

  // --- Sun page -----------------------------------------------------------

  function renderAnalemma(points) {
    var svgNode = q('#cel-analemma'), readout = q('#cel-analemma-readout');
    if (!svgNode || !points || !points.length) return;
    var W = 720, H = 400, L = 58, R = 24, T = 28, B = 48;
    var alts = points.map(function (p) { return p.alt; });
    var azs = points.map(function (p) { return p.az; });
    var aMin = Math.max(0, Math.floor(Math.min.apply(null, alts) / 10) * 10 - 5);
    var aMax = Math.min(90, Math.ceil(Math.max.apply(null, alts) / 10) * 10 + 5);
    var zMin = Math.floor(Math.min.apply(null, azs) / 5) * 5 - 2;
    var zMax = Math.ceil(Math.max.apply(null, azs) / 5) * 5 + 2;
    if (zMax - zMin < 6) { zMin -= 4; zMax += 4; }
    function X(alt) { return L + (alt - aMin) / (aMax - aMin) * (W - L - R); }
    function Y(az) { return T + (zMax - az) / (zMax - zMin) * (H - T - B); }

    var g = svg('g');
    for (var a = Math.ceil(aMin / 10) * 10; a <= aMax; a += 10) {
      g.appendChild(svg('line', {x1: X(a), y1: T, x2: X(a), y2: H - B, stroke: 'var(--line)', 'stroke-width': 1}));
      g.appendChild(svg('text', {x: X(a), y: H - B + 20, 'text-anchor': 'middle', class: 'cel-axis'}, a + '°'));
    }
    for (var z = Math.ceil(zMin / 5) * 5; z <= zMax; z += 5) {
      g.appendChild(svg('line', {x1: L, y1: Y(z), x2: W - R, y2: Y(z), stroke: 'var(--line)', 'stroke-width': 1}));
      g.appendChild(svg('text', {x: L - 10, y: Y(z) + 4, 'text-anchor': 'end', class: 'cel-axis'}, z + '°'));
    }
    g.appendChild(svg('text', {x: (L + W - R) / 2, y: H - 8, 'text-anchor': 'middle', class: 'cel-axis'}, 'Sun altitude at local noon'));
    g.appendChild(svg('text', {x: 14, y: (T + H - B) / 2, 'text-anchor': 'middle',
                               transform: 'rotate(-90 14 ' + ((T + H - B) / 2) + ')', class: 'cel-axis'}, 'Azimuth'));
    var d = points.map(function (p, i) { return (i ? 'L ' : 'M ') + X(p.alt).toFixed(1) + ' ' + Y(p.az).toFixed(1); }).join(' ');
    g.appendChild(svg('path', {d: d, fill: 'none', stroke: 'var(--cel-sun)', 'stroke-width': 2, opacity: 0.75}));
    for (var i = 0; i < points.length; i++) {
      var p = points[i];
      var tip = '<strong>' + esc(p.d) + '</strong> · altitude ' + num(p.alt, 1) + '° · azimuth ' + num(p.az, 1) + '° ' + compass(p.az);
      if (p.today) {
        g.appendChild(svg('circle', {cx: X(p.alt), cy: Y(p.az), r: 10, fill: 'none',
                                     stroke: 'var(--accent)', 'stroke-width': 2, 'data-tip': tip}));
        g.appendChild(svg('circle', {cx: X(p.alt), cy: Y(p.az), r: 5, fill: 'var(--cel-sun)',
                                     'data-tip': tip}));
        g.appendChild(svg('text', {x: X(p.alt) + 12, y: Y(p.az) - 10, class: 'cel-today-lab'}, 'Today'));
      } else {
        g.appendChild(svg('circle', {cx: X(p.alt), cy: Y(p.az), r: 3.4, fill: 'var(--cel-sun)',
                                     'data-tip': tip, class: 'cel-hit'}));
      }
    }
    svgNode.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    svgNode.innerHTML = '';
    svgNode.appendChild(g);
    readoutBind(svgNode, readout);
  }

  function renderSunPath(path) {
    var svgNode = q('#cel-sunpath'), readout = q('#cel-sunpath-readout');
    if (!svgNode || !path || !path.length) return;
    var W = 720, H = 300, L = 46, R = 20, T = 20, B = 42;
    var t0 = path[0].t, t1 = path[path.length - 1].t;
    var maxAlt = Math.max.apply(null, path.map(function (p) { return p.alt; }));
    var top = Math.ceil((maxAlt + 5) / 10) * 10;
    function X(t) { return L + (t - t0) / Math.max(1, t1 - t0) * (W - L - R); }
    function Y(alt) { return T + (top - alt) / (top + 10) * (H - T - B); }
    var g = svg('g');
    for (var a = 0; a <= top; a += 10) {
      g.appendChild(svg('line', {x1: L, y1: Y(a), x2: W - R, y2: Y(a), stroke: 'var(--line)', 'stroke-width': 1}));
      g.appendChild(svg('text', {x: L - 8, y: Y(a) + 4, 'text-anchor': 'end', class: 'cel-axis'}, a + '°'));
    }
    g.appendChild(svg('line', {x1: L, y1: Y(0), x2: W - R, y2: Y(0), stroke: 'var(--line-strong)', 'stroke-width': 1.5}));
    var d = path.map(function (p, i) { return (i ? 'L ' : 'M ') + X(p.t).toFixed(1) + ' ' + Y(p.alt).toFixed(1); }).join(' ');
    g.appendChild(svg('path', {d: d + ' L ' + X(t1) + ' ' + Y(0) + ' L ' + X(t0) + ' ' + Y(0) + ' Z',
                               fill: 'var(--cel-sun-fill)', opacity: 0.45}));
    g.appendChild(svg('path', {d: d, fill: 'none', stroke: 'var(--cel-sun)', 'stroke-width': 2.5}));
    for (var i = 0; i < path.length; i++) {
      var p = path[i], when = new Date(p.t * 1000).toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'});
      var tip = '<strong>' + esc(when) + '</strong> · altitude ' + num(p.alt, 1) + '° · azimuth ' + num(p.az, 1) + '° ' + compass(p.az);
      g.appendChild(svg('circle', {cx: X(p.t), cy: Y(p.alt), r: 3.2, fill: 'var(--cel-sun)', 'data-tip': tip, class: 'cel-hit'}));
    }
    g.appendChild(svg('text', {x: (L + W - R) / 2, y: H - 8, 'text-anchor': 'middle', class: 'cel-axis'}, 'Local clock time'));
    svgNode.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    svgNode.innerHTML = '';
    svgNode.appendChild(g);
    readoutBind(svgNode, readout);
  }

  // --- Moon page ----------------------------------------------------------

  function renderLunarMonth(month) {
    var svgNode = q('#cel-lunar'), readout = q('#cel-lunar-readout');
    if (!svgNode || !month || !month.length) return;
    var W = 1100, H = 173, r = 16;
    var step = (W - 90) / Math.max(1, month.length - 1);
    var g = svg('g');
    g.appendChild(svg('line', {x1: 45, y1: 56, x2: W - 45, y2: 56, stroke: 'var(--line)', 'stroke-dasharray': '3 4'}));
    for (var i = 0; i < month.length; i++) {
      var p = month[i], x = 45 + i * step;
      var waxing = p.phase !== null && p.phase !== undefined ? (p.today ? true : (i < month.length / 2)) : true;
      if (i > 0 && month[i - 1].phase !== null && p.phase !== null) {
        waxing = p.phase >= month[i - 1].phase;
      } else if (i < month.length - 1 && month[i + 1].phase !== null && p.phase !== null) {
        waxing = p.phase <= month[i + 1].phase;
      }
      var tip = '<strong>' + esc(p.d) + '</strong> · ' + esc(p.name || 'Moon') +
                (p.phase !== null && p.phase !== undefined ? ' · ' + num(p.phase, 0) + '% illuminated' : '');
      if (p.today) g.appendChild(svg('circle', {cx: x, cy: 56, r: r + 5, fill: 'none',
                                                stroke: 'var(--accent)', 'stroke-width': 2.5}));
      g.appendChild(phaseDisc(x, 56, r, (p.frac !== null && p.frac !== undefined ? p.frac : (p.phase || 0) / 100), waxing, tip));
      if (p.today) {
        // Today gets a dedicated two-line callout ("Today" above, date below) to never collide with neighbors.
        g.appendChild(svg('text', {x: x, y: 123, 'text-anchor': 'middle', class: 'cel-today-lab'}, 'Today'));
        g.appendChild(svg('text', {x: x, y: 141, 'text-anchor': 'middle', class: 'cel-today-lab'}, p.d));
      } else {
        if (month.length > 20 && i % 2 !== 0) continue;
        g.appendChild(svg('text', {x: x, y: 102, 'text-anchor': 'middle', class: 'cel-axis'}, p.d));
      }
    }
    svgNode.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    svgNode.innerHTML = '';
    svgNode.appendChild(g);
    readoutBind(svgNode, readout);
  }

  // --- Planets page -------------------------------------------------------

  function renderOrrery(planets) {
    var svgNode = q('#cel-orrery'), readout = q('#cel-orrery-readout');
    if (!svgNode || !planets || !planets.rows || !planets.rows.length) return;
    var W = 680, H = 600, cx = 340, cy = 300;
    function rad(au) { return 42 + 100 * Math.log10(1 + au / 0.35); }
    function pos(r, lon) {
      var t = (lon || 0) * Math.PI / 180;
      return {x: cx + r * Math.cos(t), y: cy - r * Math.sin(t)};
    }
    var g = svg('g');
    g.appendChild(svg('line', {x1: cx, y1: cy, x2: W - 30, y2: cy,
                               stroke: 'var(--line-strong)', 'stroke-width': 1, 'stroke-dasharray': '4 5'}));
    g.appendChild(svg('text', {x: W - 34, y: cy - 8, 'text-anchor': 'end', class: 'cel-axis'}, '0° vernal equinox'));
    for (var i = 0; i < planets.rows.length; i++) {
      var p = planets.rows[i], r = rad(p.au);
      g.appendChild(svg('circle', {cx: cx, cy: cy, r: r, fill: 'none',
                                   stroke: 'var(--line-strong)', 'stroke-width': 1.2,
                                   'stroke-dasharray': p.tag === 'earth' ? 'none' : '2 4'}));
    }
    g.appendChild(svg('circle', {cx: cx, cy: cy, r: 13, fill: 'var(--cel-sun)',
                                 'data-tip': '<strong>Sun</strong> · heliocentric center'}));
    g.appendChild(svg('text', {x: cx, y: cy + 30, 'text-anchor': 'middle', class: 'cel-axis'}, 'Sun'));
    for (var i = 0; i < planets.rows.length; i++) {
      var p = planets.rows[i];
      if (p.hlong === null || p.hlong === undefined) continue;
      var pt = pos(rad(p.au), p.hlong);
      var tip = '<strong>' + esc(p.name) + '</strong> · heliocentric longitude ' + num(p.hlong, 1) + '°' +
                (p.elong !== null && p.elong !== undefined ? ' · elongation ' + num(p.elong, 1) + '°' : '') +
                (p.mag !== null && p.mag !== undefined ? ' · mag ' + num(p.mag, 1) : '');
      g.appendChild(svg('circle', {cx: pt.x, cy: pt.y, r: p.tag === 'earth' ? 7 : 5.5,
                                   fill: 'var(--cel-' + esc(p.tag) + ', var(--accent))',
                                   stroke: 'var(--surface)', 'stroke-width': 1.5,
                                   'data-tip': tip, class: 'cel-hit'}));
      g.appendChild(svg('text', {x: pt.x + 9, y: pt.y - 8, class: 'cel-bodylab'}, p.name));
    }
    svgNode.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    svgNode.innerHTML = '';
    svgNode.appendChild(g);
    readoutBind(svgNode, readout);
  }

  // --- Sky dome (stars / satellites) --------------------------------------

  function domeXY(alt, az, cx, cy, R) {
    var rr = R * Math.max(0, Math.min(90, 90 - alt)) / 90;
    var t = (az || 0) * Math.PI / 180;
    return {x: cx - rr * Math.sin(t), y: cy - rr * Math.cos(t)};
  }
  function domeBase(W, H, R) {
    var cx = W / 2, cy = H / 2, g = svg('g');
    g.appendChild(svg('circle', {cx: cx, cy: cy, r: R, fill: 'var(--cel-dome-bg)',
                                 stroke: 'var(--line-strong)', 'stroke-width': 1.5}));
    [30, 60].forEach(function (alt) {
      var rr = R * (90 - alt) / 90;
      g.appendChild(svg('circle', {cx: cx, cy: cy, r: rr, fill: 'none',
                                   stroke: 'var(--line)', 'stroke-width': 1, 'stroke-dasharray': '3 5'}));
      g.appendChild(svg('text', {x: cx + 5, y: cy - rr + 14, class: 'cel-axis'}, alt + '°'));
    });
    g.appendChild(svg('line', {x1: cx - R, y1: cy, x2: cx + R, y2: cy, stroke: 'var(--line)', 'stroke-width': 1}));
    g.appendChild(svg('line', {x1: cx, y1: cy - R, x2: cx, y2: cy + R, stroke: 'var(--line)', 'stroke-width': 1}));
    [['N', cx, cy - R - 12], ['S', cx, cy + R + 22], ['E', cx - R - 22, cy + 4], ['W', cx + R + 16, cy + 4]]
      .forEach(function (c) {
        g.appendChild(svg('text', {x: c[1], y: c[2], 'text-anchor': 'middle', class: 'cel-cardinal'}, c[0]));
      });
    return g;
  }

  function bindDomeToggles(svgNode, buttonIds) {
    (buttonIds || []).forEach(function (spec) {
      var btn = q(spec[0]);
      if (!btn) return;
      var active = true;
      function apply() {
        svgNode.classList.toggle(spec[2], !active);
        btn.setAttribute('aria-pressed', active ? 'true' : 'false');
        btn.classList.toggle('is-on', active);
      }
      btn.addEventListener('click', function () { active = !active; apply(); });
      apply();
    });
  }

  function renderSkyDome(starsData) {
    var svgNode = q('#cel-dome'), readout = q('#cel-dome-readout');
    if (!svgNode || !starsData) return;
    var dome = starsData.dome || [], field = starsData.field || [], lines = starsData.lines || [];
    var W = 1100, H = 820, cx = W / 2, cy = H / 2, R = 375;
    var g = domeBase(W, H, R);

    // Constellation stick figures, then faint Hipparcos star field.
    for (var l = 0; l < lines.length; l++) {
      var poly = lines[l], d = '', sx = 0, sy = 0, n = 0;
      for (var k = 0; k < poly.pts.length; k++) {
        var p = poly.pts[k];
        if (p.alt === null || p.alt === undefined || p.az === null || p.az === undefined) continue;
        var pt = domeXY(p.alt, p.az, cx, cy, R);
        d += (d ? ' L ' : 'M ') + pt.x.toFixed(1) + ' ' + pt.y.toFixed(1);
        sx += pt.x; sy += pt.y; n++;
      }
      if (n > 1) {
        g.appendChild(svg('path', {d: d, class: 'cel-conline',
                                   'data-tip': '<strong>' + esc(poly.abbr) + '</strong> · constellation figure'}));
        if (n >= 3) {
          g.appendChild(svg('text', {x: (sx / n).toFixed(1), y: (sy / n).toFixed(1),
                                     class: 'cel-conlab', 'text-anchor': 'middle',
                                     'data-tip': '<strong>' + esc(poly.abbr) + '</strong> · constellation'},
                            poly.abbr));
        }
      }
    }
    for (var f = 0; f < field.length; f++) {
      var s = field[f];
      if (s.alt === null || s.alt === undefined || s.az === null || s.az === undefined) continue;
      var fpt = domeXY(s.alt, s.az, cx, cy, R);
      var fr = Math.max(0.75, 2.5 - (s.mag || 0) * 0.36);
      var ftip = '<strong>Star</strong> · mag ' + num(s.mag, 2) + ' · altitude ' + num(s.alt, 1) +
                 '° · azimuth ' + num(s.az, 1) + '° ' + compass(s.az);
      g.appendChild(svg('circle', {cx: fpt.x.toFixed(1), cy: fpt.y.toFixed(1), r: fr.toFixed(2),
                                   class: 'cel-fieldstar', 'data-tip': ftip}));
    }

    for (var i = 0; i < dome.length; i++) {
      var b = dome[i];
      if (b.alt === null || b.alt === undefined || b.az === null || b.az === undefined) continue;
      var pt = domeXY(b.alt, b.az, cx, cy, R);
      var tip = '<strong>' + esc(b.name) + '</strong> · altitude ' + num(b.alt, 1) + '° · azimuth ' +
                num(b.az, 1) + '° ' + compass(b.az) +
                (b.mag !== null && b.mag !== undefined ? ' · mag ' + num(b.mag, 1) : '');
      var size = b.kind === 'star' ? Math.max(1.6, Math.min(4.6, 4.1 - (b.mag || 0) * 0.6)) : 6.2;
      var fill = b.kind === 'planet' || b.kind === 'moon' || b.kind === 'sun'
        ? 'var(--cel-' + esc(b.kind) + ', var(--accent))'
        : (b.kind === 'satellite' || b.kind === 'comet' ? 'var(--cel-brass)' : 'var(--cel-star-bright, var(--cel-star))');
      g.appendChild(svg('circle', {cx: pt.x.toFixed(1), cy: pt.y.toFixed(1), r: size.toFixed(1),
                                   fill: fill, stroke: b.kind === 'star' ? 'none' : 'var(--surface)',
                                   'stroke-width': b.kind === 'star' ? 0 : 1.2,
                                   'data-tip': tip, class: 'cel-hit'}));
      if (b.kind !== 'star' || (b.mag !== null && b.mag !== undefined && b.mag < 3.5)) {
        g.appendChild(svg('text', {x: pt.x + 9, y: pt.y - 7, class: 'cel-bodylab'}, b.name));
      }
    }
    svgNode.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    svgNode.innerHTML = '';
    svgNode.appendChild(g);
    readoutBind(svgNode, readout);
    bindDomeToggles(svgNode, [['#cel-toggle-lines', 0, 'hide-conlines'],
                              ['#cel-toggle-labels', 0, 'hide-conlabels']]);
  }

  function renderPassChart(passInfo, sky) {
    var svgNode = q('#cel-passchart'), readout = q('#cel-passchart-readout');
    if (!svgNode || !passInfo) return;
    var W = 680, H = 640, R = 275;
    var g = domeBase(W, H, R);
    (sky || []).forEach(function (s) {
      if (s.mag !== null && s.mag !== undefined && s.mag > 3.5) return;
      if (s.alt === null || s.alt === undefined) return;
      var pt = domeXY(s.alt, s.az, W / 2, H / 2, R);
      g.appendChild(svg('circle', {cx: pt.x.toFixed(1), cy: pt.y.toFixed(1),
                                   r: Math.max(1.2, 3.6 - (s.mag || 0) * 0.6).toFixed(1),
                                   fill: 'var(--cel-star)', opacity: 0.7,
                                   'data-tip': '<strong>' + esc(s.name) + '</strong> · mag ' + num(s.mag, 1)}));
    });
    var az0 = passInfo.vis_start_az_deg, az1 = passInfo.vis_peak_az_deg, az2 = passInfo.vis_end_az_deg;
    if (az0 === undefined) az0 = parseFloat(passInfo.vis_start_az);
    if (az1 === undefined) az1 = parseFloat(passInfo.vis_peak_az);
    if (az2 === undefined) az2 = parseFloat(passInfo.vis_end_az);
    var alt1 = passInfo.vis_peak_alt;
    if (!isNaN(az0) && !isNaN(az1) && !isNaN(az2) && alt1 !== null && alt1 !== undefined) {
      var p0 = domeXY(10, az0, W / 2, H / 2, R);
      var p1 = domeXY(alt1, az1, W / 2, H / 2, R);
      var p2 = domeXY(10, az2, W / 2, H / 2, R);
      var d = 'M ' + p0.x.toFixed(1) + ' ' + p0.y.toFixed(1) +
              ' Q ' + p1.x.toFixed(1) + ' ' + p1.y.toFixed(1) +
              ' ' + p2.x.toFixed(1) + ' ' + p2.y.toFixed(1);
      var tip = '<strong>' + esc(passInfo.name) + '</strong> · ' + esc(passInfo.vis_start || '') +
                ' → ' + esc(passInfo.vis_end || '') + ' · peak ' + num(alt1, 0) + '° ' + compass(az1);
      g.appendChild(svg('path', {d: d, fill: 'none', stroke: 'var(--cel-brass)', 'stroke-width': 2.5,
                                 'stroke-dasharray': '6 4', 'data-tip': tip}));
      g.appendChild(svg('circle', {cx: p1.x, cy: p1.y, r: 6, fill: 'var(--cel-brass)', 'data-tip': tip}));
      [[p0, passInfo.vis_start], [p2, passInfo.vis_end]].forEach(function (pair) {
        g.appendChild(svg('text', {x: pair[0].x, y: pair[0].y - 8, 'text-anchor': 'middle',
                                   class: 'cel-today-lab'}, pair[1] || ''));
      });
    }
    svgNode.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    svgNode.innerHTML = '';
    svgNode.appendChild(g);
    readoutBind(svgNode, readout);
  }

  // --- Tables for the topic pages -----------------------------------------

  function renderPlanetTable(planets) {
    var host = q('#cel-planet-table');
    if (!host || !planets || !planets.rows) return;
    var rows = planets.rows.map(function (p) {
      return [
        '<span class="cel-body-name cel-kind-planet">' + esc(p.name) + '</span>',
        p.hlong !== null && p.hlong !== undefined ? num(p.hlong, 1) + '°' : '—',
        p.sun_au !== null && p.sun_au !== undefined ? num(p.sun_au, 2) + ' AU' : '—',
        p.elong !== null && p.elong !== undefined ? num(p.elong, 0) + '°' : '—',
        p.mag !== null && p.mag !== undefined ? num(p.mag, 1) : '—',
        esc(p.const || '—'),
        esc(p.rise || '—'), esc(p.transit || '—'), esc(p.set || '—'),
        esc(p.dist || '—')
      ];
    });
    host.innerHTML = '';
    host.appendChild(table(['Planet', 'Helio. long.', 'From Sun', 'Elongation', 'Mag', 'Const', 'Rise', 'Transit', 'Set', 'From Earth'], rows));
  }

  function renderStarTable(stars) {
    var host = q('#cel-star-table');
    if (!host || !stars || !stars.stars) return;
    var rows = stars.stars.slice(0, 10).map(function (s) {
      return ['<strong>' + esc(s.name) + '</strong>', esc(s.const || '—'),
              esc(s.rise || '—'), esc(s.transit || '—'), esc(s.set || '—'),
              num(s.mag, 2), num(s.alt, 1) + '° ' + compass(s.az)];
    });
    host.innerHTML = '';
    host.appendChild(table(['Star', 'Const', 'Rise', 'Transit', 'Set', 'Mag', 'Now'], rows));
  }

  function renderSatelliteTable(sats) {
    var host = q('#cel-sat-table');
    if (!host || !sats || !sats.rows) return;
    var rows = sats.rows.map(function (s) {
      var vis = s.visible && s.vis_start
        ? '<strong>' + esc(s.vis_start) + '</strong> → ' + esc(s.vis_end) +
          '<div class="muted">' + esc(s.vis_duration || '') +
          (s.vis_peak_alt !== null && s.vis_peak_alt !== undefined ? ' · peak ' + num(s.vis_peak_alt, 0) + '° ' + esc(s.vis_peak_az) : '') +
          '</div>'
        : '<span class="muted">No visible pass in the coming week</span>';
      return [
        '<strong>' + esc(s.name) + '</strong><div class="muted">' + esc(s.distance || '') + '</div>',
        esc(s.vis_start_az || '—') + ' → ' + esc(s.vis_peak_az || '—') + ' → ' + esc(s.vis_end_az || '—'),
        esc(s.vis_peak || '—'), vis,
        esc(s.pass_rise || '—') + '<div class="muted">' + esc(s.pass_set || '') + '</div>'
      ];
    });
    host.innerHTML = '';
    host.appendChild(table(['Satellite', 'Visible track', 'Peak time', 'Next visible pass', 'Next overhead pass'], rows));
    var comHost = q('#cel-comet-table');
    if (comHost) {
      if (!sats.comets || !sats.comets.length) {
        comHost.innerHTML = '<p class="muted">No comets are configured under <code>[Skyfield] [[Comets]]</code>.</p>';
      } else {
        comHost.innerHTML = '';
        comHost.appendChild(table(['Comet', 'Mag', 'Constellation', 'Rise', 'Set', 'Distance', 'Altitude'],
          sats.comets.map(function (c) {
            return ['<strong>' + esc(c.name) + '</strong>', num(c.mag, 1), esc(c.const || '—'),
                    esc(c.rise || '—'), esc(c.set || '—'), esc(c.distance || '—'),
                    c.alt !== null && c.alt !== undefined ? num(c.alt, 1) + '°' : '—'];
          })));
      }
    }
  }

  function renderEventList(selector, items) {
    var host = q(selector);
    if (!host) return;
    if (!items || !items.length) {
      host.innerHTML = '<p class="muted">No events available.</p>';
      return;
    }
    host.innerHTML = '<div class="cel-event-list">' + items.map(function (it) {
      return '<div><span class="cel-event-k">' + esc(it.label) + '</span><span>' + esc(it.when || '—') + '</span></div>';
    }).join('') + '</div>';
  }

  function init() {
    var node = q('#AI-Cards-celestial-data');
    if (!node) return;
    var data;
    try { data = JSON.parse(node.textContent || '{}'); }
    catch (e) { return; }

    initChips(data.chips);
    if (data.sun_moon) {
      if (q('#cel-sunmoon')) renderSunMoon(data.sun_moon);
      if (q('#cel-moontoday')) renderMoonToday(data.sun_moon);
      if (q('#cel-suntoday')) renderSunToday(data.sun_moon, data.sun);
    }
    if (data.bodies) renderBodies(data.bodies);
    if (data.shower) renderShower(data.shower);

    switch (data.page) {
      case 'today':
        break;
      case 'sun':
        if (data.sun) {
          renderAnalemma(data.sun.analemma);
          renderSunPath(data.sun.path);
          renderEventList('#cel-seasons', data.sun.seasons);
          renderEventList('#cel-sun-facts', [
            {label: 'Sun transit', when: data.sun.transit ? data.sun.transit.text : ''},
            {label: 'Sunrise azimuth', when: (data.sun.sunrise_az !== '' && data.sun.sunrise_az !== null && data.sun.sunrise_az !== undefined) ? num(data.sun.sunrise_az, 1) + '° ' + compass(data.sun.sunrise_az) : ''},
            {label: 'Equation of time', when: data.sun.equation_of_time},
            {label: 'Apparent solar time', when: data.sun.solar_time},
            {label: 'Sidereal time', when: data.sun.sidereal_time},
            {label: 'Next perihelion', when: data.sun.perihelion ? data.sun.perihelion.text : ''},
            {label: 'Next aphelion', when: data.sun.aphelion ? data.sun.aphelion.text : ''}
          ]);
        }
        break;
      case 'moon':
        if (data.moon) {
          renderLunarMonth(data.moon.month);
          renderEventList('#cel-phases', data.moon.phases);
          renderEventList('#cel-moon-events', [
            {label: 'Next supermoon', when: data.moon.supermoon ? data.moon.supermoon.text : ''},
            {label: 'Perigee', when: data.moon.perigee ? data.moon.perigee.text : ''},
            {label: 'Apogee', when: data.moon.apogee ? data.moon.apogee.text : ''},
            {label: 'Perigee distance', when: data.moon.perigee_km},
            {label: 'Next lunar eclipse', when: data.moon.eclipse ? data.moon.eclipse.text + (data.moon.eclipse_type ? ' (' + data.moon.eclipse_type + ')' : '') : ''},
            {label: 'Next solar eclipse', when: data.moon.solar_eclipse ? data.moon.solar_eclipse.text : ''}
          ]);
          renderMoonToday(data.sun_moon);
        }
        break;
      case 'planets':
        if (data.planets) {
          renderOrrery(data.planets);
          renderPlanetTable(data.planets);
        }
        break;
      case 'stars':
        if (data.stars) {
          renderSkyDome(data.stars);
          renderStarTable(data.stars);
        }
        break;
      case 'satellites':
        if (data.satellites) {
          renderPassChart(data.satellites.next_visible, data.sky);
          renderSatelliteTable(data.satellites);
          renderEventList('#cel-sat-summary', [
            {label: 'Next visible pass', when: data.satellites.next_visible
              ? data.satellites.next_visible.name + ' · ' + data.satellites.next_visible.vis_start : 'None in the coming week'},
            {label: 'Elements', when: 'CelesTrak orbital elements via weewx-skyfield'}
          ]);
        }
        break;
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();


  