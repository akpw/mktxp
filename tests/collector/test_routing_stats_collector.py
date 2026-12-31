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
import pytest

from mktxp.cli.config import MKTXPConfigKeys
from mktxp.collector.routing_stats_collector import RoutingStatsCollector


def _make_router_entry(process_rows):
    entry = MagicMock()
    entry.router_name = 'Core-GW'
    entry.router_id = {
        MKTXPConfigKeys.ROUTERBOARD_NAME: 'Core-GW',
        MKTXPConfigKeys.ROUTERBOARD_ADDRESS: '192.0.2.1',
    }
    entry.config_entry.hostname = '192.0.2.1'
    entry.config_entry.routing_stats = True
    entry.config_entry.custom_labels = None
    entry.api_connection.router_api.return_value.get_resource.return_value.get.return_value = process_rows
    return entry


def test_routing_stats_exports_subsecond_durations_accurately():
    rows = [
        {
            'tasks': 'bgp',
            'id': '*1',
            'pid': '412',
            'private-mem-blocks': '10',
            'shared-mem-blocks': '5',
            'kernel-time': '36s280ms',
            'process-time': '29s330ms',
            'max-busy': '10ms',
            'max-calc': '420ms',
        },
        {
            'tasks': 'ospf',
            'id': '*2',
            'pid': '415',
            'private-mem-blocks': '8',
            'shared-mem-blocks': '4',
            'kernel-time': '1m2s500ms',
            'process-time': '90ms',
            'max-busy': '90ms',
            'max-calc': '10ms',
        },
    ]
    entry = _make_router_entry(rows)

    with patch('mktxp.datasource.routing_stats_ds.SystemResourceMetricsDataSource.os_version', return_value='7.25.3'):
        families = {m.name: m.samples for m in RoutingStatsCollector.collect(entry)}

    pids = {s.labels['tasks']: s.labels['pid'] for s in families['mktxp_routing_stats_processes']}
    max_busy = {s.labels['tasks']: s.value for s in families['mktxp_routing_stats_max_busy']}
    max_calc = {s.labels['tasks']: s.value for s in families['mktxp_routing_stats_max_calc']}
    kernel_time = {s.labels['tasks']: s.value for s in families['mktxp_routing_stats_kernel_time']}
    process_time = {s.labels['tasks']: s.value for s in families['mktxp_routing_stats_process_time']}

    assert pids == {'bgp': '412', 'ospf': '415'}

    assert max_busy == {'bgp': pytest.approx(0.01), 'ospf': pytest.approx(0.09)}
    assert max_calc == {'bgp': pytest.approx(0.42), 'ospf': pytest.approx(0.01)}
    assert kernel_time == {'bgp': pytest.approx(36.28), 'ospf': pytest.approx(62.5)}
    assert process_time == {'bgp': pytest.approx(29.33), 'ospf': pytest.approx(0.09)}
