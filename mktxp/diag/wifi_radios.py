# coding=utf8
## Copyright (c) 2020 Arseniy Kuznetsov
##
## This program is free software; you can redistribute it and/or
## modify it under the terms of the GNU General Public License
## as published by the Free Software Foundation; either version 2
## of the License, or (at your option) any later version.
##
## This program is distributed in the hope that it will be useful,
## but WITHOUT ANY WARRANTY; without even the implied warranty of
## MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
## GNU General Public License for more details.

from mktxp.diag.base import BaseDiagHandler
from mktxp.cli.output.wifi_radios_out import WiFiRadiosOutput


class WiFiRadiosDiagHandler(BaseDiagHandler):
    """Diagnostic handler for WiFi AP radios, BSSIDs, channels, and SSIDs (read-only, no RF scan)."""

    name = "wifi_radios"
    cmd_flags = ["-wr", "--wifi-radios"]
    cmd_prefixes = ["-wr", "--wifi-radios", "--wifi-r"]
    cmd_dest = "wifi_radios"
    cmd_help = "WiFi AP radios, BSSIDs, SSIDs, channels & widths (read-only)"
    filter_group_title = "WiFi Radios Filters (-wr)"
    help_prefixes = ["-wr", "--wifi-radios", "--ssid", "--band", "--running-only", "--include-stations", "--eirp", "--sort"]

    def register_diag_cmd(self, parser_group) -> None:
        parser_group.add_argument(
            "-wr",
            "--wifi-radios",
            dest="wifi_radios",
            help=self.cmd_help,
            action="store_true",
        )

    def register_filter_options(self, parser) -> None:
        group = parser.add_argument_group(self.filter_group_title)

        group.add_argument(
            "--ssid",
            dest="ssid",
            help="Filter radios by SSID (substring or wildcard)",
            type=str,
            default=None,
            metavar="SSID",
        )

        if "--band" in parser._option_string_actions:
            act = parser._option_string_actions["--band"]
            group._group_actions.append(act)
        else:
            group.add_argument(
                "--band",
                dest="band",
                help="Filter by frequency band (e.g. 2g, 5g, 6g)",
                type=str,
                default=None,
                metavar="BAND",
            )

        group.add_argument(
            "--running-only",
            dest="running_only",
            help="Show active/running radios only (hide disabled/inactive)",
            action="store_true",
            default=False,
        )

        group.add_argument(
            "--include-stations",
            dest="include_stations",
            help="Include station-mode (client/uplink) WiFi interfaces in addition to APs",
            action="store_true",
            default=False,
        )

        group.add_argument(
            "--eirp",
            dest="eirp",
            help="Estimate EIRP for /interface/wifi by adding antenna gain (~ when using min-antenna-gain floor)",
            action="store_true",
            default=False,
        )

        group.add_argument(
            "--sort",
            dest="sort_by",
            help="Sort radios by column (interface, bssid, ssid, band, channel, width, tx_power, clients, state)",
            choices=["interface", "bssid", "ssid", "band", "channel", "width", "tx_power", "clients", "state"],
            default=None,
            metavar="COL",
        )

    def execute(self, router_entry, args: dict) -> None:
        include = args.get("include") or []
        exclude = args.get("exclude") or []
        if isinstance(include, str):
            include = [include]
        if isinstance(exclude, str):
            exclude = [exclude]

        WiFiRadiosOutput.radios_summary(
            router_entry,
            include=include,
            exclude=exclude,
            band=args.get("band"),
            ssid=args.get("ssid"),
            running_only=args.get("running_only", False),
            sort_by=args.get("sort_by"),
            include_stations=args.get("include_stations", False),
            eirp=args.get("eirp", False),
        )
