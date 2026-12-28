#errorCatcher Echo
#encoding UTF-8
## Forecast subpage selector pill. Expects $active_nav (or $nav).
#set $nav = $getVar('active_nav', '')
<div class="forecast-subnav-links" aria-label="Forecast subpages">
  <span class="forecast-subnav-links-label">Forecast pages:</span>
  <div class="forecast-pills forecast-pills-inline">
    #if $nav != 'forecast'
    <a class="forecast-pill" href="forecast.html">7 Day</a>
    #end if
    #if $nav != 'hourly'
    <a class="forecast-pill" href="forecast_hourly.html">Hourly</a>
    #end if
    #if $nav != 'alerts'
    <a class="forecast-pill" href="alerts.html">Alerts</a>
    #end if
    #if $nav != 'tides'
    <a class="forecast-pill" href="tides.html">Tides</a>
    #end if
  </div>
</div>
