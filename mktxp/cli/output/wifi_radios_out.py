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

from fnmatch import fnmatch
from mktxp.cli.output.tables import output_table, OutputWiFiRadioEntry
from mktxp.datasource.wifi_radios_ds import WiFiRadiosDataSource
from mktxp.utils.filtering import match_record


def _normalize_band_filter(band_filter: str) -> str:
    s = band_filter.strip().lower()
    if s in ('2', '2g', '2.4', '2.4g', '2.4ghz', '2ghz'):
        return '2g'
    if s in ('5', '5g', '5ghz'):
        return '5g'
    if s in ('6', '6g', '6ghz'):
        return '6g'
    return s


def _parse_leading_int(val, default=-1) -> int:
    if val is None or val == '':
        return default
    parts = str(val).strip().split()
    try:
        return int(parts[0].lstrip('~'))
    except (ValueError, IndexError):
        return default


def _sort_records(records, sort_by=None):
    band_order = {'2g': 0, '5g': 1, '6g': 2, '': 3}
    key_name = (sort_by or 'channel').strip().lower().replace('-', '_')

    if key_name == 'interface':
        return sorted(records, key=lambda r: (r.get('interface', '').lower(), r.get('bssid', '')))
    if key_name == 'bssid':
        return sorted(records, key=lambda r: (r.get('bssid', '').upper(), r.get('interface', '').lower()))
    if key_name == 'ssid':
        return sorted(records, key=lambda r: (
            (r.get('ssid') or '').lower(),
            band_order.get(r.get('band', ''), 3),
            r.get('channel_num', 9999),
            r.get('interface', '').lower(),
        ))
    if key_name == 'width':
        return sorted(records, key=lambda r: (
            _parse_leading_int(r.get('width'), default=9999),
            band_order.get(r.get('band', ''), 3),
            r.get('channel_num', 9999),
            r.get('interface', '').lower(),
        ))
    if key_name == 'tx_power':
        return sorted(records, key=lambda r: (
            -_parse_leading_int(r.get('tx_power'), default=-9999),
            r.get('interface', '').lower(),
        ))
    if key_name == 'clients':
        return sorted(records, key=lambda r: (
            -_parse_leading_int(r.get('clients'), default=-1),
            r.get('interface', '').lower(),
        ))
    if key_name == 'state':
        return sorted(records, key=lambda r: (
            (r.get('state') or '').lower(),
            r.get('interface', '').lower(),
        ))
    # Default ('channel' or 'band')
    return sorted(records, key=lambda r: (
        band_order.get(r.get('band', ''), 3),
        r.get('channel_num', 9999),
        r.get('interface', '').lower(),
    ))


class WiFiRadiosOutput:
    """WiFi AP Radios & BSSIDs CLI Output."""

    @staticmethod
    def radios_summary(
        router_entry,
        include=None,
        exclude=None,
        band=None,
        ssid=None,
        running_only=False,
        sort_by=None,
        include_stations=False,
        eirp=False,
    ):
        records = WiFiRadiosDataSource.radio_records(
            router_entry,
            include_stations=include_stations,
            eirp=eirp,
        )
        if not records:
            print('No WiFi radio interfaces found', '\n')
            return

        total_unfiltered = len(records)
        norm_band = _normalize_band_filter(band) if band else None
        ssid_pattern = ssid.strip().lower() if ssid else None

        filtered = []
        for rec in records:
            if not match_record(rec, include, exclude):
                continue
            if norm_band and rec.get('band', '').lower() != norm_band:
                continue
            if ssid_pattern:
                rec_ssid = (rec.get('ssid') or '').lower()
                if '*' in ssid_pattern or '?' in ssid_pattern:
                    if not fnmatch(rec_ssid, ssid_pattern):
                        continue
                elif ssid_pattern not in rec_ssid:
                    continue
            if running_only:
                state_val = (rec.get('state') or '').lower()
                if rec.get('disabled') or state_val == 'disabled' or 'inactive' in state_val:
                    continue
            filtered.append(rec)

        filtered = _sort_records(filtered, sort_by=sort_by)

        has_filters = bool(include or exclude or band or ssid or running_only)
        if not filtered:
            print('No matching WiFi radios found', '\n')
            return

        tbl = output_table(OutputWiFiRadioEntry)
        total_clients = 0
        for rec in filtered:
            entry_dict = {f: rec.get(f, '') for f in OutputWiFiRadioEntry._fields}
            tbl.add_row(OutputWiFiRadioEntry(**entry_dict))
            try:
                if rec.get('clients') != '':
                    total_clients += int(rec['clients'])
            except (ValueError, TypeError):
                pass

        print(tbl.draw())
        if has_filters:
            print(f'Matching WiFi radios: {len(filtered)} (Total: {total_unfiltered}, Clients: {total_clients})', '\n')
        else:
            print(f'Total WiFi radios: {len(filtered)} (Clients: {total_clients})', '\n')
