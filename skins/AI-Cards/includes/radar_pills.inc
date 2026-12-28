#errorCatcher Echo
#encoding UTF-8
## Radar subpage selector pill (Radar / Models).
## Expects $radar_tab set to 'radar' or 'models' by the calling template.
#set $radar_tab = $getVar('radar_tab', 'radar')
<div class="forecast-subnav-links" aria-label="Radar pages">
  <span class="forecast-subnav-links-label">Radar pages:</span>
  <div class="forecast-pills forecast-pills-inline">
    <a class="forecast-pill#if $radar_tab == 'radar'# is-active#end if#" href="radar.html"#if $radar_tab == 'radar'# aria-current="page"#end if#>Radar</a>
    <a class="forecast-pill#if $radar_tab == 'models'# is-active#end if#" href="models.html"#if $radar_tab == 'models'# aria-current="page"#end if#>Models</a>
  </div>
</div>
