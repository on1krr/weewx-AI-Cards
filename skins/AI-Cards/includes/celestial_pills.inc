#errorCatcher Echo
#encoding UTF-8
## Celestial subpage selector pill (six original pages).
## Expects $celestial_tab set to 'today', 'sun', 'moon', 'planets', 'stars', or 'satellites'.
#set $celestial_tab = $getVar('celestial_tab', 'today')
<div class="forecast-subnav-links" aria-label="Celestial pages">
  <span class="forecast-subnav-links-label">Celestial pages:</span>
  <div class="forecast-pills forecast-pills-inline">
    <a class="forecast-pill#if $celestial_tab == 'today'# is-active#end if#" href="celestial.html"#if $celestial_tab == 'today'# aria-current="page"#end if#>Today</a>
    <a class="forecast-pill#if $celestial_tab == 'sun'# is-active#end if#" href="celestial_sun.html"#if $celestial_tab == 'sun'# aria-current="page"#end if#>Sun</a>
    <a class="forecast-pill#if $celestial_tab == 'moon'# is-active#end if#" href="celestial_moon.html"#if $celestial_tab == 'moon'# aria-current="page"#end if#>Moon</a>
    <a class="forecast-pill#if $celestial_tab == 'planets'# is-active#end if#" href="celestial_planets.html"#if $celestial_tab == 'planets'# aria-current="page"#end if#>Planets</a>
    <a class="forecast-pill#if $celestial_tab == 'stars'# is-active#end if#" href="celestial_stars.html"#if $celestial_tab == 'stars'# aria-current="page"#end if#>Stars</a>
    <a class="forecast-pill#if $celestial_tab == 'satellites'# is-active#end if#" href="celestial_satellites.html"#if $celestial_tab == 'satellites'# aria-current="page"#end if#>Satellites</a>
  </div>
</div>
