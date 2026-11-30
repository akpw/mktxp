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

from mktxp.collector.resource_collector import SystemResourceCollector
from mktxp.datasource.system_resource_ds import SystemResourceMetricsDataSource


ROUTER_ID = {
    'routerboard_name': 'router-a',
    'routerboard_address': '192.0.2.1',
}

RESOURCE_RECORD = {
    **ROUTER_ID,
    'uptime': '3600', 'version': '7.15', 'free_memory': '100', 'total_memory': '200',
    'cpu': 'Intel(R)', 'cpu_count': '2', 'cpu_frequency': '2400', 'cpu_load': '52',
    'free_hdd_space': '10', 'total_hdd_space': '20', 'architecture_name': 'x86_64', 'board_name': 'CHR',
}


def _router_entry():
    router_entry = Mock()
    router_entry.router_id = ROUTER_ID
    router_entry.config_entry.custom_labels = False
    router_entry.config_entry.check_for_updates = False
    return router_entry


def test_cpu_core_records_read_per_core_load_and_irq():
    router_entry = _router_entry()
    router_entry.api_connection.router_api.return_value.get_resource.return_value.get.return_value = [
        {'cpu': 'cpu0', 'load': '100%', 'irq': '7%', 'disk': '0%'},
        {'cpu': 'cpu1', 'load': '4', 'irq': '0'},
    ]

    result = SystemResourceMetricsDataSource.cpu_core_records(router_entry)

    router_entry.api_connection.router_api.return_value.get_resource.assert_called_once_with('/system/resource/cpu')
    assert result == [
        {**ROUTER_ID, 'core': 'cpu0', 'load': '100', 'irq': '7'},
        {**ROUTER_ID, 'core': 'cpu1', 'load': '4', 'irq': '0'},
    ]


def test_cpu_core_records_return_none_on_api_error():
    router_entry = _router_entry()
    router_entry.api_connection.router_api.return_value.get_resource.side_effect = Exception('boom')

    assert SystemResourceMetricsDataSource.cpu_core_records(router_entry) is None


def test_resource_collector_exports_per_core_cpu_after_average_load():
    router_entry = _router_entry()

    with patch(
        'mktxp.collector.resource_collector.SystemResourceMetricsDataSource.metric_records',
        return_value=[dict(RESOURCE_RECORD)],
    ), patch(
        'mktxp.collector.resource_collector.SystemResourceMetricsDataSource.cpu_core_records',
        return_value=[
            {**ROUTER_ID, 'core': 'cpu0', 'load': '100', 'irq': '7'},
            {**ROUTER_ID, 'core': 'cpu1', 'load': '4', 'irq': None},
        ],
    ):
        metrics = list(SystemResourceCollector.collect(router_entry))

    names = [metric.name for metric in metrics]
    assert names.index('mktxp_system_cpu_core_load') == names.index('mktxp_system_cpu_load') + 1
    core_load = metrics[names.index('mktxp_system_cpu_core_load')].samples
    assert [(sample.labels['core'], float(sample.value)) for sample in core_load] == [('cpu0', 100), ('cpu1', 4)]
    core_irq = metrics[names.index('mktxp_system_cpu_core_irq')].samples
    assert [sample.labels['core'] for sample in core_irq] == ['cpu0']


def test_resource_collector_without_per_core_data():
    router_entry = _router_entry()

    with patch(
        'mktxp.collector.resource_collector.SystemResourceMetricsDataSource.metric_records',
        return_value=[dict(RESOURCE_RECORD)],
    ), patch(
        'mktxp.collector.resource_collector.SystemResourceMetricsDataSource.cpu_core_records',
        return_value=None,
    ):
        names = [metric.name for metric in SystemResourceCollector.collect(router_entry)]

    assert 'mktxp_system_cpu_load' in names
    assert 'mktxp_system_cpu_core_load' not in names
