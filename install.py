# Copyright 2026 Joe Greco
"""WeeWX extension installer for the AI-Cards skin."""

from io import StringIO

import configobj
from weecfg.extension import ExtensionInstaller


def loader():
    return AICardsInstaller()


# Leave HTML_ROOT unset so the report uses [StdReport] HTML_ROOT.
INSTALLER_CONFIG = """
[StdReport]

    [[AICardsReport]]
        skin = AI-Cards
        enable = True
"""


class AICardsInstaller(ExtensionInstaller):
    def __init__(self):
        super(AICardsInstaller, self).__init__(
            version="0.3.4",
            name='AI-Cards',
            description='Original WeeWX v5 card-based weather skin with NWS forecasts, radar, tides and celestial pages.',
            author='Joe Greco',
            config=configobj.ConfigObj(StringIO(INSTALLER_CONFIG)),
            files=[
                ('bin/user', [
                    'bin/user/ai_cards_extensions.py',
                ]),
                ('skins/AI-Cards', [
                    'skins/AI-Cards/skin.conf',
                    'skins/AI-Cards/favicon.ico',
                    'skins/AI-Cards/css/AI-Cards.css',
                    'skins/AI-Cards/js/AI-Cards.js',
                    'skins/AI-Cards/js/celestial.js',
                    'skins/AI-Cards/about.html.tmpl',
                    'skins/AI-Cards/alerts.html.tmpl',
                    'skins/AI-Cards/celestial.html.tmpl',
                    'skins/AI-Cards/celestial_moon.html.tmpl',
                    'skins/AI-Cards/celestial_planets.html.tmpl',
                    'skins/AI-Cards/celestial_satellites.html.tmpl',
                    'skins/AI-Cards/celestial_stars.html.tmpl',
                    'skins/AI-Cards/celestial_sun.html.tmpl',
                    'skins/AI-Cards/forecast.html.tmpl',
                    'skins/AI-Cards/forecast_hourly.html.tmpl',
                    'skins/AI-Cards/history.html.tmpl',
                    'skins/AI-Cards/history_week.html.tmpl',
                    'skins/AI-Cards/history_month.html.tmpl',
                    'skins/AI-Cards/history_year.html.tmpl',
                    'skins/AI-Cards/index.html.tmpl',
                    'skins/AI-Cards/models.html.tmpl',
                    'skins/AI-Cards/monthly.html.tmpl',
                    'skins/AI-Cards/radar.html.tmpl',
                    'skins/AI-Cards/statistics.html.tmpl',
                    'skins/AI-Cards/tides.html.tmpl',
                    'skins/AI-Cards/yearly.html.tmpl',
                    'skins/AI-Cards/includes/celestial_pills.inc',
                    'skins/AI-Cards/includes/footer.inc',
                    'skins/AI-Cards/includes/forecast_pills.inc',
                    'skins/AI-Cards/includes/header.inc',
                    'skins/AI-Cards/includes/head.inc',
                    'skins/AI-Cards/includes/history_pills.inc',
                    'skins/AI-Cards/includes/nws_icons.inc',
                    'skins/AI-Cards/includes/radar_pills.inc',
                ]),
            ],
        )
