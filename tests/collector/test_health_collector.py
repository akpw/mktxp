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

from unittest.mock import Mock, patch

from prometheus_client.core import CollectorRegistry
from prometheus_client.exposition import generate_latest
from prometheus_client.parser import text_string_to_metric_families

from mktxp.collector.health_collector import HealthCollector


def _router_entry(health_records):
    router_entry = Mock()
    router_entry.config_entry.health = True
    router_entry.config_entry.custom_labels = None
    router_entry.router_id = {'routerboard_name': 'test-router', 'routerboard_address': '192.168.88.1'}
    router_entry.api_connection.router_api.return_value.get_resource.return_value.get.return_value = health_records
    return router_entry


class _HealthRegistryCollector:
    def __init__(self, router_entry):
        self.router_entry = router_entry

    def collect(self):
        yield from HealthCollector.collect(self.router_entry)


def _collect(health_records):
    # Render through the Prometheus exposition format, as a scrape would
    registry = CollectorRegistry()
    registry.register(_HealthRegistryCollector(_router_entry(health_records)))
    exposition = generate_latest(registry).decode('utf-8')

    metrics = {}
    for family in text_string_to_metric_families(exposition):
        assert len(family.samples) == 1
        metrics[family.name] = family.samples[0].value
    return metrics


def test_health_collector_yields_current_metric():
    # RouterOS v7 /system/health output (name/value/type records)
    records = [
        {'name': 'voltage', 'value': '23.8', 'type': 'V'},
        {'name': 'current', 'value': '0.9', 'type': 'A'},
        {'name': 'psu1-state', 'value': 'ok', 'type': ''},
        {'name': 'psu2-state', 'value': 'fail', 'type': ''},
    ]
    metrics = _collect(records)

    assert metrics['mktxp_system_current'] == 0.9
    assert metrics['mktxp_system_routerboard_voltage'] == 23.8
    assert metrics['mktxp_system_psu1_state'] == 1
    assert metrics['mktxp_system_psu2_state'] == 0


def test_health_collector_yields_fan_state_and_poe_out_limit_power_metrics():
    # RouterOS 7.26 beta /system/health output
    records = [
        {'name': 'poe-out-consumption', 'value': '73.2', 'type': 'W'},
        {'name': 'poe-out-limit-power', 'value': '460', 'type': 'W'},
        {'name': 'fan-state', 'value': 'ok', 'type': ''},
        {'name': 'fan1-speed', 'value': '1020', 'type': 'RPM'},
        {'name': 'psu1-current', 'value': '2.8', 'type': 'A'},
    ]
    metrics = _collect(records)

    assert metrics['mktxp_system_poe_out_limit_power'] == 460
    assert metrics['mktxp_system_poe_out_consumption'] == 73.2
    assert metrics['mktxp_system_fan_state'] == 1
    assert metrics['mktxp_system_fan_one_speed'] == 1020
    assert metrics['mktxp_system_psu1_current'] == 2.8
    # psu1-current must not be reported as the generic current metric
    assert 'mktxp_system_current' not in metrics


def test_health_collector_fan_state_fail_maps_to_zero():
    metrics = _collect([{'name': 'fan-state', 'value': 'fail', 'type': ''}])
    assert metrics['mktxp_system_fan_state'] == 0


def test_health_collector_skips_when_disabled():
    router_entry = Mock()
    router_entry.config_entry.health = False

    with patch('mktxp.collector.health_collector.HealthMetricsDataSource.metric_records') as mock_ds:
        results = list(HealthCollector.collect(router_entry))

    mock_ds.assert_not_called()
    assert results == []
