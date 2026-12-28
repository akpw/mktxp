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

from mktxp.collector.ipsec_collector import IPSecCollector


def test_expired_session_does_not_overwrite_established_one():
    router_entry = Mock()
    router_entry.config_entry.ipsec = True
    router_entry.config_entry.ipsec_status = False
    router_entry.config_entry.custom_labels = False
    router_entry.config_entry.interface_name_format = 'name'
    router_entry.router_id = {'routerboard_name': 'router-a', 'routerboard_address': '192.0.2.1'}
    # the expired session of the same peer comes last, with the same labels
    router_entry.api_connection.router_api.return_value.get_resource.return_value.call.return_value = [
        {'local-address': '192.0.2.10', 'remote-address': '198.51.100.20', 'name': 'peer-a', 'state': 'established',
         'uptime': '1h', 'last-seen': '5s', 'ph2-total': '2', 'rx-bytes': '1000', 'tx-bytes': '2000',
         'rx-packets': '10', 'tx-packets': '20', 'responder': 'false', 'natt-peer': 'false', 'spii': 'aa', 'spir': '01'},
        {'local-address': '192.0.2.10', 'remote-address': '198.51.100.20', 'name': 'peer-a', 'state': 'expired',
         'last-seen': '50s', 'spii': 'bb', 'spir': '02'},
    ]

    metrics = {metric.name: metric for metric in IPSecCollector.collect(router_entry)}

    uptime = metrics['mktxp_ipsec_peer_uptime'].samples
    assert len(uptime) == 1 and float(uptime[0].value) == 3600000
    assert float(metrics['mktxp_ipsec_peer_security_association'].samples[0].value) == 2
    assert [sample.labels['state'] for sample in metrics['mktxp_ipsec_peer_state'].samples] == ['established']


def test_ipsec_collector_parses_standalone_millisecond_durations():
    router_entry = Mock()
    router_entry.router_name = 'router-a'
    router_entry.config_entry.hostname = '192.0.2.1'
    router_entry.config_entry.ipsec = True
    router_entry.config_entry.ipsec_status = False
    router_entry.config_entry.custom_labels = None
    router_entry.config_entry.interface_name_format = 'name'
    router_entry.router_id = {'routerboard_name': 'router-a', 'routerboard_address': '192.0.2.1'}
    router_entry.api_connection.router_api.return_value.get_resource.return_value.call.return_value = [
        {
            'local-address': '192.0.2.10',
            'remote-address': '198.51.100.20',
            'name': 'peer-a',
            'state': 'established',
            'uptime': '10ms',
            'last-seen': '90ms',
            'spii': 'aa',
            'spir': '01',
        },
    ]

    metrics = {m.name: m.samples for m in IPSecCollector.collect(router_entry)}
    assert {s.labels['name']: s.value for s in metrics['mktxp_ipsec_peer_uptime']} == {'peer-a': 10.0}
    assert {s.labels['name']: s.value for s in metrics['mktxp_ipsec_peer_last_seen']} == {'peer-a': 90.0}
