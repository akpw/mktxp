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

from unittest.mock import MagicMock

from mktxp.cli.config import MKTXPConfigKeys
from mktxp.collector.queue_collector import QueueSimpleCollector
from mktxp.datasource.queue_ds import QueueMetricsDataSource


def _make_router_entry(records, router_name='Core-GW', custom_labels=None):
    router_entry = MagicMock()
    router_entry.router_name = router_name
    router_entry.router_id = {
        'routerboard_name': router_name,
        'routerboard_address': '192.0.2.1',
    }
    router_entry.config_entry.hostname = '192.0.2.1'
    router_entry.config_entry.queue = True
    router_entry.config_entry.custom_labels = custom_labels
    router_entry.api_connection.router_api.return_value.get_resource.return_value.get.return_value = records
    return router_entry


def _simple_queue_row(name, up, down, parent='none'):
    pair = f'{up}/{down}'
    return {
        'name': name,
        'parent': parent,
        'packet-mark': '',
        'limit-at': '0/0',
        'max-limit': '100M/200M',
        'priority': '8/8',
        'bytes': pair,
        'packets': pair,
        'queued-bytes': pair,
        'queued-packets': pair,
        'dropped': pair,
        'rate': pair,
        'packet-rate': pair,
        'disabled': 'false',
    }


def test_simple_queue_preserves_slashes_in_non_directional_fields():
    rows = [
        _simple_queue_row('192.0.2.0/24', 100, 200, parent='wan/main'),
        _simple_queue_row('198.51.100.0/24', 300, 400, parent='wan/backup'),
    ]
    router_entry = _make_router_entry(
        rows,
        router_name='dc1/edge-01',
        custom_labels='site:eu/west',
    )
    labels = [
        'name', 'parent', 'limit_at', 'max_limit', 'priority',
        'bytes', 'packets', 'queued_bytes', 'queued_packets',
        'dropped', 'rate', 'packet_rate', 'disabled',
    ]

    records = QueueMetricsDataSource.metric_records(router_entry, metric_labels=labels, kind='simple')

    assert len(records) == 2
    assert records[0]['name'] == '192.0.2.0/24'
    assert records[1]['name'] == '198.51.100.0/24'
    assert records[0]['parent'] == 'wan/main'
    assert records[0]['routerboard_name'] == 'dc1/edge-01'
    assert records[0][MKTXPConfigKeys.CUSTOM_LABELS_METADATA_ID] == {'site': 'eu/west'}
    assert records[0]['bytes_up'] == '100'
    assert records[0]['bytes_down'] == '200'
    assert records[1]['rate_up'] == '300'
    assert records[1]['rate_down'] == '400'
    assert 'name_up' not in records[0]
    assert 'routerboard_name_up' not in records[0]


def test_simple_queue_collector_exports_distinct_subnet_queues():
    rows = [
        _simple_queue_row('192.0.2.0/24', 100, 200),
        _simple_queue_row('198.51.100.0/24', 300, 400),
        _simple_queue_row('guest-wifi', 500, 600),
    ]
    router_entry = _make_router_entry(rows, custom_labels='rack:r1/u4')
    metrics = {m.name: m.samples for m in QueueSimpleCollector.collect(router_entry)}

    up_bytes = {s.labels['name']: float(s.value) for s in metrics['mktxp_queue_simple_bytes_upload']}
    down_rates = {s.labels['name']: float(s.value) for s in metrics['mktxp_queue_simple_rates_download']}

    assert up_bytes == {
        '192.0.2.0/24': 100.0,
        '198.51.100.0/24': 300.0,
        'guest-wifi': 500.0,
    }
    assert down_rates == {
        '192.0.2.0/24': 200.0,
        '198.51.100.0/24': 400.0,
        'guest-wifi': 600.0,
    }
    for sample in metrics['mktxp_queue_simple_bytes_upload']:
        assert sample.labels['rack'] == 'r1/u4'


def test_tree_queue_is_not_split():
    rows = [{'name': '203.0.113.0/24', 'rate': '1000', 'bytes': '5000'}]
    router_entry = _make_router_entry(rows)

    records = QueueMetricsDataSource.metric_records(
        router_entry, metric_labels=['name', 'rate', 'bytes'], kind='tree'
    )

    assert records[0]['name'] == '203.0.113.0/24'
    assert records[0]['rate'] == '1000'
    assert 'rate_up' not in records[0]


def test_directional_fields_require_exact_two_part_pair():
    rows = [{
        'name': 'edge-queue',
        'rate': '1000',
        'bytes': '10/20/30',
        'dropped': '1/2',
    }]
    router_entry = _make_router_entry(rows)

    records = QueueMetricsDataSource.metric_records(
        router_entry, metric_labels=['name', 'rate', 'bytes', 'dropped'], kind='simple'
    )

    assert records[0]['rate'] == '1000'
    assert 'rate_up' not in records[0]
    assert records[0]['bytes'] == '10/20/30'
    assert 'bytes_up' not in records[0]
    assert records[0]['dropped_up'] == '1'
    assert records[0]['dropped_down'] == '2'
