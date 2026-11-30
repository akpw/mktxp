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

from mktxp.datasource.ipsec_ds import IPSecMetricsDataSource


def _router_entry(active_peers, interface_name_format='name'):
    router_entry = Mock()
    router_entry.router_id = {
        'routerboard_name': 'router-a',
        'routerboard_address': '192.0.2.1',
    }
    router_entry.config_entry.custom_labels = False
    router_entry.config_entry.interface_name_format = interface_name_format
    router_entry.api_connection.router_api.return_value.get_resource.return_value.call.return_value = active_peers
    return router_entry


def test_ipsec_datasource_drops_duplicate_and_not_established_sessions():
    router_entry = _router_entry([
        {'id': '*1', 'name': 'peer-a', 'uptime': '1h', 'spii': 'aa', 'spir': '01'},
        # the same IKE SA returned twice
        {'id': '*1', 'name': 'peer-a', 'uptime': '1h', 'spii': 'aa', 'spir': '01'},
        # expired / not established: no uptime
        {'id': '*2', 'name': 'peer-b', 'uptime': '', 'spii': 'bb', 'spir': '02'},
        {'id': '*4', 'name': 'peer-b', 'state': 'expired', 'spii': 'bc', 'spir': '06'},
        {'id': '*3', 'comment': 'Branch office', 'uptime': '5m', 'spii': 'cc', 'spir': '03'},
        # RouterOS 6 IKEv2: 'id' is the remote identity, shared by two different IKE SAs
        {'id': '198.51.100.10', 'comment': 'peer-c-1', 'uptime': '1w', 'spii': 'dd', 'spir': '04'},
        {'id': '198.51.100.10', 'comment': 'peer-c-2', 'uptime': '2m', 'spii': 'ee', 'spir': '05'},
    ])

    result = IPSecMetricsDataSource.metric_records(router_entry, metric_labels=['name'])

    assert [record['name'] for record in result] == ['peer-a', 'Branch office', 'peer-c-1', 'peer-c-2']


def test_ipsec_datasource_keeps_rows_without_spi():
    router_entry = _router_entry([
        {'name': 'peer-a', 'uptime': '1h'},
        {'name': 'peer-b', 'uptime': '2h'},
    ])

    result = IPSecMetricsDataSource.metric_records(router_entry, metric_labels=['name'])

    assert [record['name'] for record in result] == ['peer-a', 'peer-b']


def test_ipsec_datasource_name_format_with_and_without_peer_name():
    active_peers = [
        {'name': 'peer-a', 'comment': 'Office A', 'uptime': '1h', 'spii': 'aa', 'spir': '01'},
        {'comment': 'Office B', 'uptime': '1h', 'spii': 'bb', 'spir': '02'},
    ]

    by_format = {
        name_format: [record['name'] for record in IPSecMetricsDataSource.metric_records(
            _router_entry([dict(r) for r in active_peers], name_format), metric_labels=['name'])]
        for name_format in ('name', 'comment')
    }

    assert by_format['name'] == ['peer-a', 'Office B']
    assert by_format['comment'] == ['Office A', 'Office B']


def test_ipsec_datasource_does_not_modify_shared_records():
    active_peers = [{'name': '', 'comment': 'Office A', 'uptime': '1h', 'spii': 'aa', 'spir': '01'}]

    IPSecMetricsDataSource.metric_records(_router_entry(None), metric_labels=['name'], active_peers=active_peers)

    assert active_peers == [{'name': '', 'comment': 'Office A', 'uptime': '1h', 'spii': 'aa', 'spir': '01'}]
