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

from mktxp.collector.bfd_collector import BFDCollector


def test_bfd_collector_parses_standalone_millisecond_uptime_and_intervals():
    router_entry = Mock()
    router_entry.router_name = 'router-a'
    router_entry.config_entry.hostname = '192.0.2.1'
    router_entry.config_entry.bfd = True
    router_entry.config_entry.custom_labels = None
    router_entry.router_id = {'routerboard_name': 'router-a', 'routerboard_address': '192.0.2.1'}
    router_entry.api_connection.router_api.return_value.get_resource.return_value.get.return_value = [
        {
            'local-address': '192.0.2.1',
            'remote-address': '192.0.2.2',
            'interface': 'ether1',
            'multiplier': '5',
            'hold-time': '500ms',
            'actual-tx-interval': '100ms',
            'desired-tx-interval': '100ms',
            'packets-rx': '10',
            'packets-tx': '12',
            'state-changes': '1',
            'up': 'true',
            'uptime': '10ms',
        },
        {
            'local-address': '192.0.2.1',
            'remote-address': '192.0.2.3',
            'interface': 'ether2',
            'multiplier': '5',
            'hold-time': '90ms',
            'actual-tx-interval': '50ms',
            'desired-tx-interval': '50ms',
            'packets-rx': '20',
            'packets-tx': '22',
            'state-changes': '2',
            'up': 'true',
            'uptime': '420ms',
        },
    ]

    metrics = {m.name: m.samples for m in BFDCollector.collect(router_entry)}
    uptime = {s.labels['remote_address']: s.value for s in metrics['mktxp_bfd_uptime']}
    hold_time = {s.labels['remote_address']: s.value for s in metrics['mktxp_bfd_hold_time']}

    assert uptime == {'192.0.2.2': pytest.approx(10.0), '192.0.2.3': pytest.approx(420.0)}
    assert hold_time == {'192.0.2.2': pytest.approx(500.0), '192.0.2.3': pytest.approx(90.0)}
