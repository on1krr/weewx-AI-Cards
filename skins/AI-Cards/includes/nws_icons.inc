## Emit the weewx-nws drawn icon definitions once per page.
## $nwsforecast.icon() emits <use> elements that resolve against these symbols.
#errorCatcher Echo
#encoding UTF-8
#if $varExists('nwsforecast')
$nwsforecast.icon_sprite
#end if
