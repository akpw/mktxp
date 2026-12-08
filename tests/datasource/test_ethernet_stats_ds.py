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

from mktxp.datasource.ethernet_stats_ds import EthernetStatsMetricsDataSource


def _router_entry(records):
    router_entry = Mock()
    router_entry.router_id = {'routerboard_name': 'test-router', 'routerboard_address': '192.168.88.1'}
    router_entry.config_entry.custom_labels = None
    router_entry.config_entry.interface_name_format = 'name'
    router_entry.api_connection.router_api.return_value.get_resource.return_value.call.return_value = records
    return router_entry


def test_reads_ethernet_print_stats_once():
    router_entry = _router_entry([{'name': 'ether1', 'rx-fcs-error': '5'}])

    EthernetStatsMetricsDataSource.metric_records(router_entry)

    api = router_entry.api_connection.router_api.return_value
    api.get_resource.assert_called_once_with('/interface/ethernet')
    api.get_resource.return_value.call.assert_called_once_with('print', {'stats': ''})


def test_records_have_normalised_keys_and_router_id():
    router_entry = _router_entry([{'name': 'ether1', 'rx-fcs-error': '5', 'tx-rx-64': '1'}])

    records = EthernetStatsMetricsDataSource.metric_records(router_entry)

    assert records == [{
        'name': 'ether1', 'default_name': 'ether1', 'rx_fcs_error': '5', 'tx_rx_64': '1',
        'routerboard_name': 'test-router', 'routerboard_address': '192.168.88.1',
    }]


def test_keeps_counters_reported_only_by_later_ports():
    router_entry = _router_entry([
        {'name': 'ether1', 'rx-fcs-error': '0'},
        {'name': 'qsfp28-1-1', 'rx-fcs-error': '1', 'rx-error-events': '2'},
    ])

    records = EthernetStatsMetricsDataSource.metric_records(router_entry)

    assert records[1]['rx_error_events'] == '2'
    assert 'rx_error_events' not in records[0]


def test_router_error_returns_none():
    router_entry = _router_entry([])
    router_entry.api_connection.router_api.return_value.get_resource.side_effect = Exception('timeout')

    assert EthernetStatsMetricsDataSource.metric_records(router_entry) is None
