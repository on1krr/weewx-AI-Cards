#errorCatcher Echo
#encoding UTF-8
#include "includes/nws_icons.inc"
## Expects $active_nav set globally by page (home, forecast, hourly, alerts, tides, radar, models, history*, celestial, about)
#set $nav = $getVar('active_nav', '')
#set $header_period = None
#if $varExists('nwsforecast')
  #try
    #set $h_periods = $nwsforecast.twelve_hour_forecasts(1)
    #if len($h_periods) > 0
      #set $header_period = $h_periods[0]
    #end if
  #except
    #set $header_period = None
  #end try
#end if
<div class="site-top">
  <header class="masthead">
    <div class="masthead-inner">
      <a class="brand" href="index.html" aria-label="$Extras.station_name home">
        <span class="brand-mark" aria-hidden="true">
          #if $header_period and $header_period.iconUrl
            $nwsforecast.icon($header_period.iconUrl, 'wxi brand-icon')
          #else
            <svg viewBox="0 0 32 32" width="34" height="34" role="img" focusable="false">
              <defs>
                <linearGradient id="AI-Cards-sky" x1="0" y1="0" x2="1" y2="1">
                  <stop offset="0%" stop-color="currentColor" stop-opacity="0.95"/>
                  <stop offset="100%" stop-color="currentColor" stop-opacity="0.55"/>
                </linearGradient>
              </defs>
              <circle cx="16" cy="16" r="13" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.9"/>
              <path d="M8 20.5h11a3.5 3.5 0 0 0 0-7 4.8 4.8 0 0 0-9.2-1.4A3.2 3.2 0 0 0 8 20.5Z" fill="url(#AI-Cards-sky)" opacity="0.9"/>
              <path d="M10.5 23.5l1.2 2.2M16 23.5l1.2 2.2M21 23.5l1.2 2.2" stroke="currentColor" stroke-width="1.2" stroke-linecap="round"/>
            </svg>
          #end if
        </span>
        <span class="brand-text">
          <span class="brand-name">$Extras.station_name</span>
          <span class="brand-tag">$Extras.site_tagline</span>
        </span>
      </a>

      <div class="masthead-right">
        <div class="status-pill" title="Station observation time">
          <span class="status-dot" aria-hidden="true"></span>
          <span class="status-label">Updated</span>
          <time class="status-time" datetime="$current.dateTime.format('%Y-%m-%dT%H:%M:%S')">$current.dateTime</time>
        </div>

        <div class="theme-switch" aria-label="Color theme">
          <span class="theme-switch-label">Theme</span>
          <div class="theme-segmented" role="radiogroup" aria-label="Color theme">
            <button type="button" class="theme-btn" data-theme-choice="light" aria-pressed="false">Light</button>
            <button type="button" class="theme-btn" data-theme-choice="auto" aria-pressed="false">Auto</button>
            <button type="button" class="theme-btn" data-theme-choice="dark" aria-pressed="false">Dark</button>
          </div>
        </div>
      </div>
    </div>
  </header>

  <nav class="main-nav" aria-label="Primary">
    <div class="main-nav-inner">
      <a class="nav-link#if $nav == 'home'# is-active#end if#" href="index.html"#if $nav == 'home'# aria-current="page"#end if#>Current</a>
      <a class="nav-link#if $nav in ['forecast', 'hourly', 'alerts', 'tides']# is-active#end if#" href="forecast.html"#if $nav == 'forecast'# aria-current="page"#end if#>Forecast</a>
      <a class="nav-link#if $nav in ['radar', 'models']# is-active#end if#" href="radar.html"#if $nav in ['radar', 'models']# aria-current="page"#end if#>Radar</a>
      <a class="nav-link#if $nav in ['history', 'history_graphs', 'history_day', 'history_week', 'history_month', 'history_year', 'highs_lows', 'monthly_reports', 'yearly_reports']# is-active#end if#" href="history.html"#if $nav in ['history', 'history_graphs', 'history_day', 'history_week', 'history_month', 'history_year']# aria-current="page"#end if#>History</a>
      <a class="nav-link#if $nav == 'celestial'# is-active#end if#" href="celestial.html"#if $nav == 'celestial'# aria-current="page"#end if#>Celestial</a>
      <a class="nav-link" href="loopdata/index.html">Loopdata</a>
      <a class="nav-link#if $nav == 'about'# is-active#end if#" href="about.html"#if $nav == 'about'# aria-current="page"#end if#>About</a>
    </div>
  </nav>
</div>
## Conditional active-NWS-alert banner shown beneath the masthead on every page.
## Alerts come from weewx-nws. Bind the list once and hide the banner entirely
## when there are no active alerts (or the extension has not produced any yet).
#set $ai_cards_alerts = []
#if $varExists('nws_alerts')
  #set $ai_cards_alerts = $nws_alerts
#elif $varExists('nwsforecast')
  #try
    #set $ai_cards_alerts = $nwsforecast.ordered($nwsforecast.alerts())
  #except
    #try
      #set $ai_cards_alerts = $nwsforecast.alerts()
    #except
      #set $ai_cards_alerts = []
    #end try
  #end try
#end if
#if len($ai_cards_alerts) > 0
  #set $ai_cards_top_alert = $ai_cards_alerts[0]
  #set $ai_cards_sev = 'unknown'
  #set $ai_cards_sev_label = 'Unknown'
  #if $ai_cards_top_alert.severity
    #set $ai_cards_sev = str($ai_cards_top_alert.severity).lower()
    #set $ai_cards_sev_label = $ai_cards_top_alert.severity
  #end if
  #set $ai_cards_more = len($ai_cards_alerts) - 1
  <div class="alert-banner-wrap">
    <section class="alert-banner alert-banner-active sev-$ai_cards_sev" aria-label="Active National Weather Service alert">
      <div class="alert-banner-inner">
        <div class="alert-banner-icon" aria-hidden="true">!</div>
        <div class="alert-banner-body">
          <div class="alert-banner-kicker">Active NWS alert &middot; $ai_cards_sev_label</div>
          <a class="alert-banner-link" href="alerts.html">
            #if $ai_cards_top_alert.nwsHeadline
              $nwsforecast.nice_caps($ai_cards_top_alert.nwsHeadline)
            #elif $ai_cards_top_alert.headline
              $ai_cards_top_alert.headline
            #else
              $ai_cards_top_alert.event
            #end if
          </a>
          #if $ai_cards_more > 0
            <span class="alert-banner-more">+$ai_cards_more more</span>
          #end if
        </div>
        <a class="alert-banner-cta" href="alerts.html">View alerts &rarr;</a>
      </div>
    </section>
  </div>
#end if
