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

from unittest.mock import MagicMock, patch

from mktxp.datasource.wifi_radios_ds import (
    freq_to_band_and_channel,
    parse_channel_info,
    WiFiRadiosDataSource,
)
from mktxp.cli.output.wifi_radios_out import WiFiRadiosOutput
from mktxp.diag.registry import DiagRegistry


def test_freq_to_band_and_channel():
    assert freq_to_band_and_channel(2412) == ('2g', 1)
    assert freq_to_band_and_channel(2437) == ('2g', 6)
    assert freq_to_band_and_channel(2462) == ('2g', 11)
    assert freq_to_band_and_channel(2484) == ('2g', 14)
    assert freq_to_band_and_channel(5180) == ('5g', 36)
    assert freq_to_band_and_channel(5680) == ('5g', 136)
    assert freq_to_band_and_channel(5745) == ('5g', 149)
    assert freq_to_band_and_channel(5955) == ('6g', 1)


def test_parse_channel_info_formats():
    # RouterOS 7 /interface/wifi 2.4GHz 20MHz
    r = parse_channel_info('2462/ax', fallback_tx_power='15')
    assert r['band'] == '2g'
    assert r['channel'] == '11 (2462)'
    assert r['width'] == '20 MHz'
    assert r['tx_power'] == '15 dBm'

    # RouterOS 7 /interface/wifi 5GHz 80MHz DFS
    r = parse_channel_info('5680/ax/eCee/D', fallback_tx_power='25')
    assert r['band'] == '5g'
    assert r['channel'] == '136 (5680)'
    assert r['width'] == '80 MHz'
    assert r['tx_power'] == '25 dBm'

    # Legacy CAPsMAN / wireless 2.4GHz
    r = parse_channel_info('2437/20/gn(30dBm)')
    assert r['band'] == '2g'
    assert r['channel'] == '6 (2437)'
    assert r['width'] == '20 MHz'
    assert r['tx_power'] == '30 dBm'

    # Legacy CAPsMAN / wireless 5GHz 80MHz
    r = parse_channel_info('5745/20-Ceee/ac(30dBm)')
    assert r['band'] == '5g'
    assert r['channel'] == '149 (5745)'
    assert r['width'] == '80 MHz'
    assert r['tx_power'] == '30 dBm'

    # 80+80 MHz bonded -> 160 MHz
    r = parse_channel_info('5260/20-Ceee/ac/DP(20dBm)+5775/80(27dBm)')
    assert r['band'] == '5g'
    assert r['channel'] == '52 (5260)'
    assert r['width'] == '160 MHz'
    assert r['tx_power'] == '20 dBm'


def _mock_router_with_resources(resource_map):
    router_entry = MagicMock()
    router_entry.router_name = 'Core-GW'
    router_entry.config_entry.hostname = '192.0.2.1'

    def get_resource(path):
        if path not in resource_map:
            raise RuntimeError('no such command')
        return resource_map[path]

    router_entry.api_connection.router_api.return_value.get_resource.side_effect = get_resource
    return router_entry


def test_wifi_radios_datasource_collects_and_deduplicates_without_scanning():
    wifi_res = MagicMock()
    wifi_res.get.return_value = [
        {'id': '*1', 'name': 'AP-East-2G', 'mac-address': '02:00:00:00:01:01', 'configuration.ssid': 'IoT-2G', 'disabled': 'false', 'running': 'false', 'bound': 'true'},
        {'id': '*2', 'name': 'AP-East-2G-2', 'mac-address': '02:00:00:00:01:02', 'configuration.ssid': 'CorpWiFi', 'disabled': 'false', 'running': 'false', 'bound': 'true', 'master-interface': 'AP-East-2G'},
    ]
    wifi_res.call.side_effect = lambda action, params: (
        [{'channel': '2462/ax', 'registered-peers': '0', 'state': 'running', 'tx-power': '15'}]
        if params['numbers'] == '*1'
        else [{'channel': '2462/ax', 'registered-peers': '3', 'state': 'running', 'tx-power': '15'}]
    )

    caps_res = MagicMock()
    caps_res.get.return_value = [
        {'id': '*82', 'name': 'AP-Main-2G', 'mac-address': '02:00:00:00:02:01', 'master-interface': 'none', 'configuration': 'cfg-iot-2g', 'current-state': 'running-ap', 'current-channel': '2412/20/gn(30dBm)', 'current-registered-clients': '0', 'disabled': 'false'},
        {'id': '*83', 'name': 'AP-Main-2G-2', 'mac-address': '02:00:00:00:02:02', 'master-interface': 'AP-Main-2G', 'configuration': 'cfg-corp', 'current-state': 'running-ap', 'current-registered-clients': '12', 'disabled': 'false'},
    ]
    caps_cfg_res = MagicMock()
    caps_cfg_res.get.return_value = [
        {'name': 'cfg-iot-2g', 'ssid': 'IoT-2G'},
        {'name': 'cfg-corp', 'ssid': 'CorpWiFi'},
    ]

    wireless_res = MagicMock()
    # Duplicate BSSID already owned by /caps-man/interface must be skipped
    wireless_res.get.return_value = [
        {'id': '*A', 'name': 'wlan2G', 'mac-address': '02:00:00:00:02:01', 'ssid': 'Stale-Local', 'disabled': 'false', 'running': 'true'},
    ]

    router_entry = _mock_router_with_resources({
        '/interface/wifi': wifi_res,
        '/caps-man/interface': caps_res,
        '/caps-man/configuration': caps_cfg_res,
        '/interface/wireless': wireless_res,
    })

    records = WiFiRadiosDataSource.radio_records(router_entry)
    assert len(records) == 4
    by_iface = {r['interface']: r for r in records}

    assert by_iface['AP-East-2G']['bssid'] == '02:00:00:00:01:01'
    assert by_iface['AP-East-2G']['channel'] == '11 (2462)'
    assert by_iface['AP-East-2G-2']['clients'] == '3'
    assert by_iface['AP-Main-2G']['ssid'] == 'IoT-2G'
    assert by_iface['AP-Main-2G-2']['ssid'] == 'CorpWiFi'
    assert by_iface['AP-Main-2G-2']['channel'] == '1 (2412)'  # inherited from master AP-Main-2G
    assert 'wlan2G' not in by_iface  # deduplicated against CAPsMAN

    # Ensure no RF scan was ever invoked
    for call_args in wifi_res.call.call_args_list:
        assert call_args[0][0] == 'monitor'


def test_wifi_radios_output_filters_by_bssid_band_ssid_and_running(capsys):
    sample_records = [
        {'interface': 'AP-East-2G', 'bssid': '02:00:00:00:01:01', 'ssid': 'IoT-2G', 'band': '2g', 'channel': '11 (2462)', 'channel_num': 11, 'width': '20 MHz', 'tx_power': '15 dBm', 'clients': '0', 'state': 'running', 'disabled': False},
        {'interface': 'AP-Lobby-5G', 'bssid': '02:00:00:00:03:01', 'ssid': 'CorpWiFi-5G', 'band': '5g', 'channel': '136 (5680)', 'channel_num': 136, 'width': '80 MHz', 'tx_power': '25 dBm', 'clients': '2', 'state': 'running', 'disabled': False},
        {'interface': 'AP-Old-5G', 'bssid': '02:00:00:00:09:99', 'ssid': 'Guest', 'band': '5g', 'channel': '', 'channel_num': 9999, 'width': '', 'tx_power': '', 'clients': '', 'state': 'disabled', 'disabled': True},
        {'interface': 'Uplink-Idle', 'bssid': '', 'ssid': 'Backhaul', 'band': '5g', 'channel': '', 'channel_num': 9999, 'width': '', 'tx_power': '', 'clients': '', 'state': 'station (inactive)', 'disabled': False},
    ]

    router_entry = MagicMock()
    with patch.object(WiFiRadiosDataSource, 'radio_records', return_value=sample_records):
        # Filter by BSSID via -in
        WiFiRadiosOutput.radios_summary(router_entry, include=['02:00:00:00:01:01'])
        out = capsys.readouterr().out
        assert 'AP-East-2G' in out
        assert 'AP-Lobby-5G' not in out
        assert 'Matching WiFi radios: 1 (Total: 4, Clients: 0)' in out

        # Filter by band + running_only (hides disabled APs and inactive stations)
        WiFiRadiosOutput.radios_summary(router_entry, band='5g', running_only=True)
        out = capsys.readouterr().out
        assert 'AP-Lobby-5G' in out
        assert 'AP-Old-5G' not in out
        assert 'Uplink-Idle' not in out
        assert 'Matching WiFi radios: 1 (Total: 4, Clients: 2)' in out

        # Filter by SSID wildcard
        WiFiRadiosOutput.radios_summary(router_entry, ssid='Corp*')
        out = capsys.readouterr().out
        assert 'AP-Lobby-5G' in out
        assert 'AP-East-2G' not in out
        assert 'AP-Old-5G' not in out


def test_wifi_radios_handler_registered():
    handler = DiagRegistry.get_active_handler({'wifi_radios': True})
    assert handler is not None
    assert handler.name == 'wifi_radios'


def test_wifi_radios_sorting(capsys):
    sample_records = [
        {'interface': 'AP-West-2G', 'bssid': '02:00:00:00:03:02', 'ssid': 'CorpWiFi', 'band': '2g', 'channel': '1 (2412)', 'channel_num': 1, 'width': '20 MHz', 'tx_power': '15 dBm', 'clients': '8', 'state': 'running', 'disabled': False},
        {'interface': 'AP-East-2G', 'bssid': '02:00:00:00:01:01', 'ssid': 'IoT-2G', 'band': '2g', 'channel': '11 (2462)', 'channel_num': 11, 'width': '20 MHz', 'tx_power': '25 dBm', 'clients': '0', 'state': 'running', 'disabled': False},
        {'interface': 'AP-Main-2G', 'bssid': '02:00:00:00:02:02', 'ssid': 'CorpWiFi', 'band': '2g', 'channel': '1 (2412)', 'channel_num': 1, 'width': '20 MHz', 'tx_power': '30 dBm', 'clients': '28', 'state': 'running-ap', 'disabled': False},
    ]
    router_entry = MagicMock()
    with patch.object(WiFiRadiosDataSource, 'radio_records', return_value=sample_records):
        WiFiRadiosOutput.radios_summary(router_entry, sort_by='interface')
        out = capsys.readouterr().out
        assert out.index('AP-East-2G') < out.index('AP-Main-2G') < out.index('AP-West-2G')

        WiFiRadiosOutput.radios_summary(router_entry, sort_by='clients')
        out = capsys.readouterr().out
        assert out.index('AP-Main-2G') < out.index('AP-West-2G') < out.index('AP-East-2G')

        WiFiRadiosOutput.radios_summary(router_entry, sort_by='ssid')
        out = capsys.readouterr().out
        assert out.index('AP-Main-2G') < out.index('AP-West-2G') < out.index('AP-East-2G')

        WiFiRadiosOutput.radios_summary(router_entry, sort_by='bssid')
        out = capsys.readouterr().out
        assert out.index('AP-East-2G') < out.index('AP-Main-2G') < out.index('AP-West-2G')


def test_wifi_radios_supports_pre_713_wifiwave2():
    ww2_res = MagicMock()
    ww2_res.get.return_value = [
        {'id': '*1', 'name': 'wifi1', 'mac-address': '02:00:00:00:04:01', 'configuration.ssid': 'CorpWiFi', 'disabled': 'false', 'running': 'true'},
    ]
    ww2_res.call.return_value = [{'channel': '5180/ax/Ceee', 'registered-peers': '4', 'state': 'running', 'tx-power': '20'}]

    router_entry = _mock_router_with_resources({'/interface/wifiwave2': ww2_res})
    records = WiFiRadiosDataSource.radio_records(router_entry)

    assert len(records) == 1
    assert records[0]['source'] == 'wifiwave2'
    assert records[0]['bssid'] == '02:00:00:00:04:01'
    assert records[0]['channel'] == '36 (5180)'
    assert records[0]['clients'] == '4'


def test_wifi_radios_excludes_station_mode_by_default():
    wifi_res = MagicMock()
    wifi_res.get.return_value = [
        {'id': '*1', 'name': 'AP-Main-2G', 'mac-address': '02:00:00:00:05:01', 'configuration.ssid': 'CorpWiFi', 'configuration.mode': 'ap', 'disabled': 'false', 'running': 'true'},
        {'id': '*2', 'name': 'Uplink-5G', 'mac-address': '02:00:00:00:05:99', 'configuration.ssid': 'Backhaul', 'configuration.mode': 'station-bridge', 'disabled': 'false', 'running': 'true'},
    ]
    wifi_res.call.side_effect = lambda action, params: (
        [{'channel': '2412/ax', 'registered-peers': '5', 'state': 'running', 'tx-power': '18'}]
        if params['numbers'] == '*1'
        else [{'channel': '5680/ax/eCee/D', 'state': 'authorized', 'bssid': '02:00:00:00:06:01', 'tx-power': '25'}]
    )

    router_entry = _mock_router_with_resources({'/interface/wifi': wifi_res})

    # Default: AP interfaces only (station excluded so its own MAC is never shown as a BSSID)
    ap_only = WiFiRadiosDataSource.radio_records(router_entry)
    assert [r['interface'] for r in ap_only] == ['AP-Main-2G']

    # Opt-in: station included with clear state label and connected AP BSSID (not station's own MAC)
    all_radios = WiFiRadiosDataSource.radio_records(router_entry, include_stations=True)
    assert [r['interface'] for r in all_radios] == ['AP-Main-2G', 'Uplink-5G']
    station = all_radios[1]
    assert station['state'] == 'station (authorized)'
    assert station['bssid'] == '02:00:00:00:06:01'
    assert station['clients'] == ''


def test_wifi_radios_eirp_normalization():
    wifi_res = MagicMock()
    wifi_res.get.return_value = [
        {'id': '*1', 'name': 'AP-East-5G', 'mac-address': '02:00:00:00:07:01', 'configuration.ssid': 'CorpWiFi-5G', 'disabled': 'false', 'running': 'true'},
        {'id': '*2', 'name': 'AP-East-5G-2', 'mac-address': '02:00:00:00:07:02', 'configuration.ssid': 'Guest-5G', 'master-interface': 'AP-East-5G', 'disabled': 'false', 'running': 'true'},
        {'id': '*3', 'name': 'AP-West-5G', 'mac-address': '02:00:00:00:07:03', 'configuration.ssid': 'CorpWiFi-5G', 'configuration.antenna-gain': '6', 'disabled': 'false', 'running': 'true'},
        {'id': '*4', 'name': 'AP-NoGain-5G', 'mac-address': '02:00:00:00:07:04', 'configuration.ssid': 'CorpWiFi-5G', 'disabled': 'false', 'running': 'true'},
    ]
    wifi_res.call.return_value = [{'channel': '5180/ax/Ceee/I', 'registered-peers': '2', 'state': 'running', 'tx-power': '18'}]

    radio_res = MagicMock()
    radio_res.get.return_value = [
        {'interface': 'AP-East-5G', 'radio-mac': '02:00:00:00:07:01', 'min-antenna-gain': '5'},
        {'interface': 'AP-West-5G', 'radio-mac': '02:00:00:00:07:03', 'min-antenna-gain': '5'},
    ]

    caps_res = MagicMock()
    caps_res.get.return_value = [
        {'id': '*82', 'name': 'AP-Main-5G', 'mac-address': '02:00:00:00:08:01', 'master-interface': 'none', 'configuration': 'cfg-5g', 'current-state': 'running-ap', 'current-channel': '5260/20-Ceee/ac(23dBm)', 'current-registered-clients': '1', 'disabled': 'false'},
    ]
    caps_cfg_res = MagicMock()
    caps_cfg_res.get.return_value = [{'name': 'cfg-5g', 'ssid': 'CorpWiFi-5G'}]

    router_entry = _mock_router_with_resources({
        '/interface/wifi': wifi_res,
        '/interface/wifi/radio': radio_res,
        '/caps-man/interface': caps_res,
        '/caps-man/configuration': caps_cfg_res,
    })

    # Default: raw conducted TX for /interface/wifi, raw reported value for /caps-man
    raw_records = {r['interface']: r for r in WiFiRadiosDataSource.radio_records(router_entry, eirp=False)}
    assert raw_records['AP-East-5G']['tx_power'] == '18 dBm'
    assert raw_records['AP-Main-5G']['tx_power'] == '23 dBm'

    # With eirp=True: min-antenna-gain-only rows are prefixed with '~', explicit antenna-gain is exact,
    # and missing gain is explicitly labeled as raw conducted TX
    eirp_records = {r['interface']: r for r in WiFiRadiosDataSource.radio_records(router_entry, eirp=True)}
    assert eirp_records['AP-East-5G']['tx_power'] == '~23 dBm (18+5)'
    assert eirp_records['AP-East-5G-2']['tx_power'] == '~23 dBm (18+5)'
    assert eirp_records['AP-West-5G']['tx_power'] == '24 dBm (18+6)'
    assert eirp_records['AP-NoGain-5G']['tx_power'] == '18 dBm (tx)'
    assert eirp_records['AP-Main-5G']['tx_power'] == '23 dBm'

