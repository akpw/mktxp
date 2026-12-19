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

import re
from typing import Dict, List, Optional, Tuple


_FREQ_RGX = re.compile(r'^(\d{4})')
_TX_POWER_RGX = re.compile(r'\((\d+)\s*dBm\)', re.IGNORECASE)
_WIDTH_CE_RGX = re.compile(r'\b([Ce]{2,8})\b')
_WIDTH_MHZ_RGX = re.compile(r'\b(20|40|80|160|320)(?:mhz)?\b', re.IGNORECASE)


def freq_to_band_and_channel(freq_mhz: int) -> Tuple[str, Optional[int]]:
    """Convert a WiFi center/primary frequency in MHz to (band, channel_number)."""
    if 2412 <= freq_mhz <= 2472:
        return '2g', (freq_mhz - 2407) // 5
    if freq_mhz == 2484:
        return '2g', 14
    if 5180 <= freq_mhz <= 5885:
        return '5g', (freq_mhz - 5000) // 5
    if 5955 <= freq_mhz <= 7115:
        return '6g', (freq_mhz - 5950) // 5
    if 2400 <= freq_mhz < 2500:
        return '2g', None
    if 5000 <= freq_mhz < 5925:
        return '5g', None
    if 5925 <= freq_mhz <= 7125:
        return '6g', None
    return '', None


def normalize_band_hint(raw_band: Optional[str]) -> str:
    """Normalize RouterOS band strings like '2ghz-ax', '5ghz-a/n/ac', '6ghz-ax' to '2g'/'5g'/'6g'."""
    if not raw_band:
        return ''
    s = str(raw_band).lower()
    if s.startswith('2'):
        return '2g'
    if s.startswith('5'):
        return '5g'
    if s.startswith('6'):
        return '6g'
    return ''


def parse_channel_info(
    raw_channel: Optional[str],
    fallback_band: Optional[str] = None,
    fallback_width: Optional[str] = None,
    fallback_freq: Optional[str] = None,
    fallback_tx_power: Optional[str] = None,
) -> Dict[str, str]:
    """Parse RouterOS monitor/current-channel strings into band, channel, width, tx_power.

    Examples:
      '2462/ax' -> band='2g', channel='11 (2462)', width='20 MHz'
      '5680/ax/eCee/D' -> band='5g', channel='136 (5680)', width='80 MHz'
      '2437/20/gn(30dBm)' -> band='2g', channel='6 (2437)', width='20 MHz', tx_power='30 dBm'
      '5745/20-Ceee/ac(30dBm)' -> band='5g', channel='149 (5745)', width='80 MHz', tx_power='30 dBm'
      '5260/20-Ceee/ac/DP(20dBm)+5775/80(27dBm)' -> band='5g', channel='52 (5260)', width='160 MHz', tx_power='20 dBm'
    """
    raw = str(raw_channel).strip() if raw_channel else ''
    band = ''
    channel_str = ''
    channel_num: Optional[int] = None
    width_str = ''
    tx_power_str = ''

    # Frequency & channel number
    freq_match = _FREQ_RGX.match(raw) if raw else None
    if not freq_match and fallback_freq:
        freq_match = _FREQ_RGX.match(str(fallback_freq).strip())
    if freq_match:
        freq_mhz = int(freq_match.group(1))
        band, channel_num = freq_to_band_and_channel(freq_mhz)
        if channel_num is not None:
            channel_str = f'{channel_num} ({freq_mhz})'
        else:
            channel_str = str(freq_mhz)

    if not band:
        band = normalize_band_hint(fallback_band)

    # Channel width
    if raw:
        if '+' in raw:
            # e.g. 80+80 MHz bonded
            width_str = '160 MHz'
        else:
            ce_match = _WIDTH_CE_RGX.search(raw)
            if ce_match:
                width_str = f'{len(ce_match.group(1)) * 20} MHz'
            else:
                mhz_match = _WIDTH_MHZ_RGX.search(raw)
                if mhz_match:
                    width_str = f'{mhz_match.group(1)} MHz'
                elif freq_match:
                    # RouterOS 7 /interface/wifi omits width token for default 20 MHz (e.g. '2462/ax')
                    width_str = '20 MHz'

    if not width_str and fallback_width:
        fw = str(fallback_width).strip()
        ce_match = _WIDTH_CE_RGX.search(fw)
        if ce_match:
            width_str = f'{len(ce_match.group(1)) * 20} MHz'
        else:
            mhz_match = _WIDTH_MHZ_RGX.search(fw)
            if mhz_match:
                width_str = f'{mhz_match.group(1)} MHz'

    # TX power
    if fallback_tx_power is not None and str(fallback_tx_power).strip() != '':
        tp = str(fallback_tx_power).strip()
        tx_power_str = tp if tp.lower().endswith('dbm') else f'{tp} dBm'
    elif raw:
        tp_match = _TX_POWER_RGX.search(raw)
        if tp_match:
            tx_power_str = f'{tp_match.group(1)} dBm'

    return {
        'band': band,
        'channel': channel_str,
        'channel_num': channel_num if channel_num is not None else 9999,
        'width': width_str,
        'tx_power': tx_power_str,
    }


class WiFiRadiosDataSource:
    """Read-only data source for WiFi AP radios & BSSIDs across /interface/wifi,
    /interface/wifiwave2, /caps-man/interface, and /interface/wireless. Never invokes RF scans.
    """

    @staticmethod
    def _is_station(raw_mode: Optional[str], mon_state: Optional[str]) -> bool:
        mode = (raw_mode or '').strip().lower()
        state = (mon_state or '').strip().lower()
        return mode.startswith('station') or state in ('authorized', 'connected-to-ess', 'searching-for-network')

    @staticmethod
    def radio_records(router_entry, include_stations: bool = False, eirp: bool = False) -> List[Dict]:
        api = router_entry.api_connection.router_api()
        records: List[Dict] = []

        # 1. RouterOS 7 /interface/wifi (7.13+) or /interface/wifiwave2 (< 7.13)
        records.extend(
            WiFiRadiosDataSource._collect_wifi(
                api,
                router_entry,
                include_stations=include_stations,
                eirp=eirp,
            )
        )

        # 2. Legacy CAPsMAN v1 (/caps-man/interface)
        capsman_records = WiFiRadiosDataSource._collect_capsman(api)
        records.extend(capsman_records)
        capsman_bssids = {r['bssid'].upper() for r in capsman_records if r.get('bssid')}

        # 3. Legacy /interface/wireless (skip BSSIDs already reported authoritatively by /caps-man/interface)
        records.extend(
            WiFiRadiosDataSource._collect_wireless(
                api,
                router_entry,
                skip_bssids=capsman_bssids,
                include_stations=include_stations,
            )
        )

        return records

    @staticmethod
    def _parse_int(val) -> Optional[int]:
        if val is None or str(val).strip() == '':
            return None
        try:
            return int(str(val).strip())
        except ValueError:
            return None

    @staticmethod
    def _collect_wifi(api, router_entry, include_stations: bool = False, eirp: bool = False) -> List[Dict]:
        res = None
        items = None
        source_name = 'wifi'
        base_path = '/interface/wifi'
        for path, src in (('/interface/wifi', 'wifi'), ('/interface/wifiwave2', 'wifiwave2')):
            try:
                candidate = api.get_resource(path)
                fetched = candidate.get()
                if fetched:
                    res = candidate
                    items = fetched
                    source_name = src
                    base_path = path
                    break
            except Exception:
                continue
        if not items or res is None:
            return []

        radio_min_gain_by_iface: Dict[str, int] = {}
        radio_min_gain_by_mac: Dict[str, int] = {}
        if eirp:
            try:
                for radio in api.get_resource(f'{base_path}/radio').get():
                    gain = WiFiRadiosDataSource._parse_int(radio.get('min-antenna-gain'))
                    if gain is None:
                        continue
                    if radio.get('interface'):
                        radio_min_gain_by_iface[radio['interface']] = gain
                    if radio.get('radio-mac'):
                        radio_min_gain_by_mac[radio['radio-mac'].upper()] = gain
            except Exception:
                pass

        master_cfg_gain_by_name: Dict[str, int] = {}
        for item in items:
            if not item.get('master-interface') and item.get('name'):
                cg = WiFiRadiosDataSource._parse_int(item.get('configuration.antenna-gain') or item.get('antenna-gain'))
                if cg is not None:
                    master_cfg_gain_by_name[item['name']] = cg

        records: List[Dict] = []
        master_channel_by_name: Dict[str, str] = {}
        monitors_by_name: Dict[str, Dict] = {}

        for item in items:
            name = item.get('name', '')
            if item.get('disabled') == 'true':
                monitors_by_name[name] = {}
                continue
            target_id = item.get('id') or item.get('.id')
            mon: Dict = {}
            if target_id:
                try:
                    reply = res.call('monitor', {'once': '', 'numbers': target_id})
                    if reply:
                        mon = reply[0]
                except Exception:
                    mon = {}
            monitors_by_name[name] = mon
            if mon.get('channel') and not item.get('master-interface'):
                master_channel_by_name[name] = mon['channel']

        for item in items:
            name = item.get('name', '')
            mon = monitors_by_name.get(name, {})
            raw_mode = item.get('configuration.mode') or item.get('mode')
            is_station = WiFiRadiosDataSource._is_station(raw_mode, mon.get('state'))
            if is_station and not include_stations:
                continue

            master = item.get('master-interface', '')
            raw_ch = mon.get('channel') or (master_channel_by_name.get(master) if master else None)
            ch_info = parse_channel_info(
                raw_ch,
                fallback_band=item.get('channel.band'),
                fallback_width=item.get('channel.width'),
                fallback_freq=item.get('channel.frequency'),
                fallback_tx_power=mon.get('tx-power'),
            )
            tx_power_str = ch_info['tx_power']
            if eirp:
                conducted = WiFiRadiosDataSource._parse_int(mon.get('tx-power'))
                if conducted is not None:
                    mac_upper = (item.get('mac-address') or '').upper()
                    min_gain = (
                        radio_min_gain_by_iface.get(name)
                        if name in radio_min_gain_by_iface
                        else radio_min_gain_by_iface.get(master)
                        if master in radio_min_gain_by_iface
                        else radio_min_gain_by_mac.get(mac_upper)
                    )
                    cfg_gain = WiFiRadiosDataSource._parse_int(
                        item.get('configuration.antenna-gain') or item.get('antenna-gain')
                    )
                    if cfg_gain is None and master:
                        cfg_gain = master_cfg_gain_by_name.get(master)
                    gains = [g for g in (min_gain, cfg_gain) if g is not None]
                    if gains:
                        eff_gain = max(gains)
                        # Prefix with '~' when derived only from hardware min-antenna-gain (lower bound)
                        is_estimate = cfg_gain is None or (min_gain is not None and min_gain > cfg_gain)
                        prefix = '~' if is_estimate else ''
                        tx_power_str = f'{prefix}{conducted + eff_gain} dBm ({conducted}+{eff_gain})'
                    else:
                        # Neither configured gain nor hardware min-antenna-gain available; mark as raw TX
                        tx_power_str = f'{conducted} dBm (tx)'

            disabled = item.get('disabled') == 'true'
            if disabled:
                state = 'disabled'
            else:
                base_state = mon.get('state') or ('running' if item.get('running') == 'true' else ('bound' if item.get('bound') == 'true' else 'inactive'))
                state = f'station ({base_state})' if is_station else base_state

            # For station interfaces, report the connected AP's BSSID (from monitor) rather than the station's own MAC
            bssid = mon.get('bssid', '') if is_station else item.get('mac-address', '')
            clients = '' if is_station else mon.get('registered-peers', mon.get('registered-clients', ''))
            records.append({
                'interface': name,
                'bssid': bssid,
                'ssid': item.get('configuration.ssid', '') or item.get('ssid', ''),
                'band': ch_info['band'],
                'channel': ch_info['channel'],
                'channel_num': ch_info['channel_num'],
                'width': ch_info['width'],
                'tx_power': tx_power_str,
                'clients': str(clients) if clients != '' and clients is not None else '',
                'state': state,
                'source': source_name,
                'disabled': disabled,
                'is_station': is_station,
            })

        return records

    @staticmethod
    def _collect_capsman(api) -> List[Dict]:
        try:
            res = api.get_resource('/caps-man/interface')
            items = res.get()
        except Exception:
            return []
        if not items:
            return []

        # Map configuration profile name -> SSID
        cfg_ssid: Dict[str, str] = {}
        try:
            for cfg in api.get_resource('/caps-man/configuration').get():
                if cfg.get('name') and cfg.get('ssid'):
                    cfg_ssid[cfg['name']] = cfg['ssid']
        except Exception:
            pass

        master_channel: Dict[str, str] = {}
        for item in items:
            if item.get('current-channel') and item.get('name'):
                master_channel[item['name']] = item['current-channel']

        records: List[Dict] = []
        for item in items:
            name = item.get('name', '')
            master = item.get('master-interface', '')
            if master == 'none':
                master = ''
            raw_ch = item.get('current-channel') or (master_channel.get(master) if master else None)
            ch_info = parse_channel_info(
                raw_ch,
                fallback_band=item.get('channel.band'),
                fallback_width=item.get('channel.width'),
            )
            ssid = item.get('configuration.ssid') or cfg_ssid.get(item.get('configuration', ''), '')
            disabled = item.get('disabled') == 'true'
            if disabled:
                state = 'disabled'
            else:
                state = item.get('current-state') or ('running' if item.get('running') == 'true' else 'inactive')
            clients = item.get('current-registered-clients', '')
            records.append({
                'interface': name,
                'bssid': item.get('mac-address') or item.get('radio-mac', ''),
                'ssid': ssid,
                'band': ch_info['band'],
                'channel': ch_info['channel'],
                'channel_num': ch_info['channel_num'],
                'width': ch_info['width'],
                'tx_power': ch_info['tx_power'],
                'clients': str(clients) if clients != '' and clients is not None else '',
                'state': state,
                'source': 'capsman',
                'disabled': disabled,
            })

        return records

    @staticmethod
    def _collect_wireless(api, router_entry, skip_bssids=None, include_stations: bool = False) -> List[Dict]:
        skip_bssids = skip_bssids or set()
        try:
            res = api.get_resource('/interface/wireless')
            items = res.get()
        except Exception:
            return []
        if not items:
            return []

        monitors_by_name: Dict[str, Dict] = {}
        master_channel_by_name: Dict[str, str] = {}
        for item in items:
            name = item.get('name', '')
            mac = (item.get('mac-address') or '').upper()
            if mac and mac in skip_bssids:
                continue
            if item.get('disabled') == 'true':
                monitors_by_name[name] = {}
                continue
            target_id = item.get('id') or item.get('.id')
            mon: Dict = {}
            if target_id:
                try:
                    reply = res.call('monitor', {'once': '', 'numbers': target_id})
                    if reply:
                        mon = reply[0]
                except Exception:
                    mon = {}
            monitors_by_name[name] = mon
            if mon.get('channel') and not item.get('master-interface'):
                master_channel_by_name[name] = mon['channel']

        records: List[Dict] = []
        for item in items:
            mac = item.get('mac-address', '')
            if mac and mac.upper() in skip_bssids:
                continue
            name = item.get('name', '')
            mon = monitors_by_name.get(name, {})
            is_station = WiFiRadiosDataSource._is_station(item.get('mode'), mon.get('status'))
            if is_station and not include_stations:
                continue

            master = item.get('master-interface', '')
            raw_ch = mon.get('channel') or (master_channel_by_name.get(master) if master else None)
            ch_info = parse_channel_info(
                raw_ch,
                fallback_band=item.get('band'),
                fallback_width=item.get('channel-width'),
                fallback_freq=item.get('frequency'),
            )
            disabled = item.get('disabled') == 'true'
            if disabled:
                state = 'disabled'
            else:
                base_state = mon.get('status') or ('running' if item.get('running') == 'true' else 'inactive')
                state = f'station ({base_state})' if is_station else base_state
            bssid = mon.get('bssid', '') if is_station else mac
            clients = '' if is_station else mon.get('registered-clients', '')
            records.append({
                'interface': name,
                'bssid': bssid,
                'ssid': item.get('ssid', ''),
                'band': ch_info['band'],
                'channel': ch_info['channel'],
                'channel_num': ch_info['channel_num'],
                'width': ch_info['width'],
                'tx_power': ch_info['tx_power'],
                'clients': str(clients) if clients != '' and clients is not None else '',
                'state': state,
                'source': 'wireless',
                'disabled': disabled,
                'is_station': is_station,
            })

        return records
