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

from unittest.mock import Mock

from mktxp.datasource.ups_ds import UPSMetricsDataSource


# APC Back-UPS BE850G2 on USB (HID), RouterOS 7.24; the serial number is left out
UPS_PRINT = [{
    'id': '*1', 'name': 'apc', 'port': 'usbhid1', 'model': 'Back-UPS BE850G2  FW:497200G -497300G',
    'load': '0', 'on-line': 'true', 'nominal-battery-voltage': '12V', 'offline-time': '0s',
    'min-runtime': '5m', 'alarm-setting': 'immediate',
}]
UPS_MONITOR = [{
    'on-line': 'true', 'runtime-left': '1h10m49s', 'battery-charge': '98', 'battery-voltage': '13.6V',
    'line-voltage': '230V', 'load': '0', 'hid-self-test': 'no',
}]


def _router_entry(print_records, monitor_records = None):
    router_entry = Mock()
    router_entry.router_id = {'routerboard_name': 'test-router', 'routerboard_address': '192.168.88.1'}
    router_entry.config_entry.custom_labels = None
    resource = router_entry.api_connection.router_api.return_value.get_resource.return_value
    resource.get.return_value = print_records
    resource.call.return_value = monitor_records or []
    return router_entry


def test_reads_print_then_monitor_once_per_ups():
    router_entry = _router_entry(UPS_PRINT * 2, UPS_MONITOR)

    UPSMetricsDataSource.metric_records(router_entry)

    api = router_entry.api_connection.router_api.return_value
    api.get_resource.assert_called_once_with('/system/ups')
    assert api.get_resource.return_value.call.call_args_list == [
        (('monitor', {'once': '', 'numbers': '0'}),),
        (('monitor', {'once': '', 'numbers': '1'}),),
    ]


def test_record_takes_live_values_from_monitor_and_name_model_from_print():
    router_entry = _router_entry(UPS_PRINT, [dict(UPS_MONITOR[0], load = '40')])

    records = UPSMetricsDataSource.metric_records(router_entry, metric_labels = ['name', 'model', 'load', 'battery_voltage', 'on_line'])

    assert records == [{
        'name': 'apc', 'model': 'Back-UPS BE850G2  FW:497200G -497300G', 'load': '40', 'battery_voltage': '13.6V', 'on_line': 'true',
        'routerboard_name': 'test-router', 'routerboard_address': '192.168.88.1',
    }]


def test_no_ups_configured_returns_no_records_and_says_so(capsys):
    router_entry = _router_entry([])

    assert UPSMetricsDataSource.metric_records(router_entry) == []
    router_entry.api_connection.router_api.return_value.get_resource.return_value.call.assert_not_called()
    assert 'no UPS is configured' in capsys.readouterr().out


def test_missing_ups_package_returns_no_records_and_says_so(capsys):
    router_entry = _router_entry([])
    router_entry.api_connection.router_api.return_value.get_resource.return_value.get.side_effect = \
        Exception('Error "no such command prefix" executing command b\'/system/ups/print\'')

    assert UPSMetricsDataSource.metric_records(router_entry) == []
    assert 'is the ups package installed' in capsys.readouterr().out


def test_empty_monitor_reply_skips_that_ups_and_says_so(capsys):
    router_entry = _router_entry([dict(UPS_PRINT[0], name = 'apc'), dict(UPS_PRINT[0], name = 'apc2')])
    router_entry.api_connection.router_api.return_value.get_resource.return_value.call.side_effect = [[], UPS_MONITOR]

    records = UPSMetricsDataSource.metric_records(router_entry, metric_labels = ['name'])

    assert [record['name'] for record in records] == ['apc2']
    assert 'Empty UPS monitor reply for apc ' in capsys.readouterr().out


def test_other_router_error_returns_none():
    router_entry = _router_entry([])
    router_entry.api_connection.router_api.return_value.get_resource.side_effect = Exception('timeout')

    assert UPSMetricsDataSource.metric_records(router_entry) is None


def test_failing_monitor_skips_only_that_ups():
    router_entry = _router_entry([dict(UPS_PRINT[0], name = 'apc'), dict(UPS_PRINT[0], name = 'apc2')])
    router_entry.api_connection.router_api.return_value.get_resource.return_value.call.side_effect = [
        Exception('device not ready'), UPS_MONITOR,
    ]

    records = UPSMetricsDataSource.metric_records(router_entry, metric_labels = ['name'])

    assert [record['name'] for record in records] == ['apc2']
