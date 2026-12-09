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

import pytest

from mktxp.collector.ups_collector import UPSCollector
from mktxp.datasource.ups_ds import UPSMetricsDataSource


# APC Back-UPS BE850G2 on USB (HID), RouterOS 7.24, values as exported on that router
# (runtime 4249 s = 1h10m49s). The serial number is left out.
UPS_PRINT = [{
    'id': '*1', 'name': 'apc', 'port': 'usbhid1', 'model': 'Back-UPS BE850G2  FW:497200G -497300G',
    'load': '0', 'on-line': 'true', 'nominal-battery-voltage': '12V', 'offline-time': '0s',
    'min-runtime': '5m', 'alarm-setting': 'immediate',
}]
HID_ON_LINE = {
    'on-line': 'true', 'runtime-left': '1h10m49s', 'battery-charge': '98', 'battery-voltage': '13.6V',
    'line-voltage': '230V', 'load': '0', 'hid-self-test': 'no',
}
# on battery the BE850G2 reports on-battery and no line-voltage
HID_ON_BATTERY = {
    'on-line': 'false', 'on-battery': 'true', 'runtime-left': '45m', 'battery-charge': '87',
    'battery-voltage': '12.9V', 'load': '0',
}


def _router_entry(print_records, monitor_records, *, enabled = True):
    router_entry = Mock()
    router_entry.router_id = {'routerboard_name': 'test-router', 'routerboard_address': '192.168.88.1'}
    router_entry.config_entry.ups = enabled
    router_entry.config_entry.custom_labels = None
    resource = router_entry.api_connection.router_api.return_value.get_resource.return_value
    resource.get.return_value = print_records
    resource.call.side_effect = [[record] for record in monitor_records]
    return router_entry


def _collect(print_records, monitor_records, **kwargs):
    return {metric.name: metric for metric in UPSCollector.collect(_router_entry(print_records, monitor_records, **kwargs))}


def _samples(metrics, name):
    return {
        tuple(sorted((key, value) for key, value in sample.labels.items()
                     if key not in ('routerboard_name', 'routerboard_address'))): float(sample.value)
        for sample in metrics[name].samples
    }


UPS1 = (('model', 'Back-UPS BE850G2  FW:497200G -497300G'), ('name', 'apc'))


@pytest.fixture(autouse=True)
def _reset_reported():
    UPSMetricsDataSource._reported.clear()
    yield
    UPSMetricsDataSource._reported.clear()


def test_disabled_by_config_makes_no_api_calls():
    router_entry = _router_entry(UPS_PRINT, [HID_ON_LINE], enabled = False)

    assert list(UPSCollector.collect(router_entry)) == []
    router_entry.api_connection.router_api.assert_not_called()


def test_on_line_metrics():
    metrics = _collect(UPS_PRINT, [HID_ON_LINE])

    assert _samples(metrics, 'mktxp_ups_on_line') == {UPS1: 1.0}
    assert _samples(metrics, 'mktxp_ups_on_battery') == {UPS1: 0.0}
    assert _samples(metrics, 'mktxp_ups_battery_charge') == {UPS1: 98.0}
    assert _samples(metrics, 'mktxp_ups_runtime_left_seconds') == {UPS1: 4249.0}
    assert _samples(metrics, 'mktxp_ups_battery_voltage') == {UPS1: 13.6}
    assert _samples(metrics, 'mktxp_ups_line_voltage') == {UPS1: 230.0}
    assert _samples(metrics, 'mktxp_ups_load') == {UPS1: 0.0}


def test_on_battery_metrics_and_missing_fields_are_left_out():
    metrics = _collect(UPS_PRINT, [HID_ON_BATTERY])

    assert _samples(metrics, 'mktxp_ups_on_line') == {UPS1: 0.0}
    assert _samples(metrics, 'mktxp_ups_on_battery') == {UPS1: 1.0}
    assert _samples(metrics, 'mktxp_ups_runtime_left_seconds') == {UPS1: 2700.0}
    # no line-voltage while on battery: no series instead of a fabricated 0
    assert 'mktxp_ups_line_voltage' not in metrics


def test_cli_style_yes_no_clock_and_percent_values():
    metrics = _collect(UPS_PRINT, [{'on-line': 'yes', 'battery-charge': '100%', 'load': '12%', 'runtime-left': '01:11:00'}])

    assert _samples(metrics, 'mktxp_ups_on_line') == {UPS1: 1.0}
    assert _samples(metrics, 'mktxp_ups_battery_charge') == {UPS1: 100.0}
    assert _samples(metrics, 'mktxp_ups_load') == {UPS1: 12.0}
    assert _samples(metrics, 'mktxp_ups_runtime_left_seconds') == {UPS1: 4260.0}


def test_unparseable_values_are_left_out():
    metrics = _collect(UPS_PRINT, [{'on-line': 'unknown', 'runtime-left': 'n/a', 'battery-charge': '90'}])

    assert 'mktxp_ups_on_line' not in metrics
    assert 'mktxp_ups_on_battery' not in metrics
    assert 'mktxp_ups_runtime_left_seconds' not in metrics
    assert _samples(metrics, 'mktxp_ups_battery_charge') == {UPS1: 90.0}


def test_one_series_per_ups():
    ups2 = dict(UPS_PRINT[0], name = 'ups2', model = 'Smart-UPS 750')
    metrics = _collect(UPS_PRINT + [ups2], [HID_ON_LINE, HID_ON_BATTERY])

    assert _samples(metrics, 'mktxp_ups_on_battery') == {
        UPS1: 0.0,
        (('model', 'Smart-UPS 750'), ('name', 'ups2')): 1.0,
    }


def test_no_ups_configured_yields_nothing():
    assert _collect([], []) == {}


def test_missing_ups_package_yields_nothing():
    router_entry = _router_entry([], [])
    router_entry.api_connection.router_api.return_value.get_resource.return_value.get.side_effect = \
        Exception('no such command prefix')

    assert list(UPSCollector.collect(router_entry)) == []
