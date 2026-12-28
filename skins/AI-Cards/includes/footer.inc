#errorCatcher Echo
#encoding UTF-8
<footer class="site-footer">
  <div class="site-footer-inner">
    <div class="footer-col">
      <div class="footer-title">$Extras.station_name</div>
      <div class="footer-text">$Extras.site_tagline</div>
      <div class="footer-text small">Station time: $current.dateTime</div>
    </div>
    <div class="footer-col">
      <div class="footer-title">Location</div>
      <div class="footer-text">$station.location</div>
      <div class="footer-text small">Lat $station.latitude_f &middot; Lon $station.longitude_f &middot; Elev $station.altitude</div>
    </div>
    <div class="footer-col">
      <div class="footer-title">Data sources</div>
      <div class="footer-text">Local station (WeeWX) &middot; NWS forecast/alerts &middot; XTide tides</div>
      <div class="footer-text small">$Extras.footer_note &middot; Skin: AI-Cards $Extras.version</div>
    </div>
  </div>
</footer>
<script src="js/AI-Cards.js?v=$Extras.version"></script>
