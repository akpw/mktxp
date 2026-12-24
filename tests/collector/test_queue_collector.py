# coding=utf8
# Copyright (c) 2020 Arseniy Kuznetsov
#
# This program is free software; you can redistribute it and/or
# modify it under the terms of the GNU General Public License
# as published by the Free Software Foundation; either version 2
# of the License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.

import pytest
from unittest.mock import MagicMock
from mktxp.collector.queue_collector import QueueSimpleCollector


def _queue(name, upload, download):
    pair = f'{upload}/{download}'
    return {'id': '*1', 'name': name, 'parent': 'none', 'limit-at': '0/0', 'max-limit': '10000000/20000000', 'priority': '8/8',
            'bytes': pair, 'packets': pair, 'queued-bytes': pair, 'queued-packets': pair, 'dropped': pair, 'rate': pair,
            'packet-rate': pair, 'disabled': 'false'}


def _collect(queues, router_name='router'):
    router_entry = MagicMock()
    router_entry.router_id = {'routerboard_name': router_name, 'routerboard_address': '10.0.0.1'}
    router_entry.config_entry.queue = True
    router_entry.config_entry.custom_labels = None
    router_entry.api_connection.router_api.return_value.get_resource.return_value.get.return_value = queues
    return {metric.name: metric.samples for metric in QueueSimpleCollector.collect(router_entry)}


@pytest.mark.parametrize("metric, position", [
    ('mktxp_queue_simple_rates_upload', 0),
    ('mktxp_queue_simple_rates_download', 1),
    ('mktxp_queue_simple_bytes_upload', 0),
    ('mktxp_queue_simple_bytes_download', 1),
    ('mktxp_queue_simple_dropped_upload', 0),
    ('mktxp_queue_simple_dropped_download', 1),
])
def test_simple_queue_names_with_slash(metric, position):
    """Queues that are named after their subnet keep their name and do not replace each other"""
    samples = _collect([_queue('192.168.10.0/24', 100, 200), _queue('192.168.20.0/24', 300, 400), _queue('guests', 500, 600)])[metric]

    assert {sample.labels['name']: float(sample.value) for sample in samples} == {
        '192.168.10.0/24': (100, 200)[position],
        '192.168.20.0/24': (300, 400)[position],
        'guests': (500, 600)[position],
    }


def test_simple_queue_router_name_with_slash():
    samples = _collect([_queue('guests', 500, 600)], router_name='office/1')['mktxp_queue_simple_bytes_upload']

    assert [sample.labels['routerboard_name'] for sample in samples] == ['office/1']
