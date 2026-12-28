#errorCatcher Echo
#encoding UTF-8
## History subpage selector pill. Expects $active_nav (or $nav).
#set $nav = $getVar('active_nav', '')
<div class="forecast-subnav-links" aria-label="History subpages">
  <span class="forecast-subnav-links-label">History pages:</span>
  <div class="forecast-pills forecast-pills-inline">
    #if $nav not in ['history', 'history_graphs', 'history_day', 'history_week', 'history_month', 'history_year']
    <a class="forecast-pill" href="history.html">Graphs</a>
    #end if
    #if $nav != 'highs_lows'
    <a class="forecast-pill" href="statistics.html">Highs &amp; Lows</a>
    #end if
    #if $nav != 'monthly_reports'
    <a class="forecast-pill" href="monthly.html">Monthly</a>
    #end if
    #if $nav != 'yearly_reports'
    <a class="forecast-pill" href="yearly.html">Yearly</a>
    #end if
  </div>
</div>
