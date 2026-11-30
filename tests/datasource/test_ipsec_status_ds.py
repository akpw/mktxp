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

from mktxp.datasource.ipsec_status_ds import IPSecStatusMetricsDataSource, INSTALLED_SA_FIELDS


ROUTER_ID = {
    'routerboard_name': 'router-a',
    'routerboard_address': '192.0.2.1',
}

# RouterOS 6.49 shapes (values replaced)
ROS6_PEERS = [
    {'name': 'peer-disabled', 'address': '198.51.100.40/32', 'local-address': '192.0.2.10', 'profile': 'profile-a', 'dynamic': 'false', 'disabled': 'true'},
    {'name': 'gre-peer-a', 'address': '198.51.100.20/32', 'local-address': '192.0.2.10', 'profile': 'default', 'dynamic': 'true', 'disabled': 'false'},
    {'name': 'peer-b', 'address': '198.51.100.10/32', 'local-address': '192.0.2.10', 'profile': 'default', 'dynamic': 'false', 'disabled': 'false', 'comment': 'peer b '},
    {'name': 'gre-peer-c', 'address': '198.51.100.30/32', 'local-address': '192.0.2.30', 'profile': 'default', 'dynamic': 'true', 'disabled': 'false'},
    {'name': 'peer-idle', 'address': '203.0.113.20/32', 'local-address': '192.0.2.10', 'profile': 'profile-b', 'dynamic': 'false', 'disabled': 'false'},
]
ROS6_ACTIVE_PEERS = [
    {'id': '198.51.100.10', 'local-address': '192.0.2.10', 'remote-address': '198.51.100.10', 'state': 'established', 'uptime': '1w1d7h45m18s', 'ph2-total': '1', 'spii': 'a1', 'spir': 'b1', 'comment': 'peer b'},
    {'id': '*921', 'local-address': '192.0.2.10', 'remote-address': '198.51.100.20', 'state': 'expired', 'spii': 'a2', 'spir': 'b2', 'comment': 'gre-peer-a'},
    {'id': '*922', 'local-address': '192.0.2.30', 'remote-address': '198.51.100.30', 'state': 'established', 'uptime': '16h2m48s', 'ph2-total': '2', 'spii': 'a3', 'spir': 'b3', 'comment': 'gre-peer-c'},
    {'id': '*92E', 'local-address': '192.0.2.10', 'remote-address': '198.51.100.20', 'state': 'established', 'uptime': '1h1m52s', 'ph2-total': '2', 'spii': 'a4', 'spir': 'b4', 'comment': 'gre-peer-a'},
    # session from a peer that is not configured here
    {'id': '*999', 'local-address': '192.0.2.10', 'remote-address': '203.0.113.99', 'state': 'established', 'spii': 'a5', 'spir': 'b5'},
]
# RouterOS 7: simultaneous negotiation leaves two sessions per state
ROS7_PEERS = [
    {'name': 'gre-peer-d(x)', 'address': '198.51.100.50/32', 'local-address': '192.0.2.50', 'profile': 'default', 'dynamic': 'true', 'disabled': 'false'},
]
ROS7_ACTIVE_PEERS = [
    {'id': '*AEF', 'local-address': '192.0.2.50', 'remote-address': '198.51.100.50', 'state': 'expired', 'side': 'initiator', 'spii': 'c1', 'spir': 'd1'},
    {'id': '*AF0', 'local-address': '192.0.2.50', 'remote-address': '198.51.100.50', 'state': 'expired', 'side': 'responder', 'spii': 'c2', 'spir': 'd2'},
    {'id': '*AF6', 'local-address': '192.0.2.50', 'remote-address': '198.51.100.50', 'state': 'established', 'side': 'initiator', 'uptime': '3h43m45s', 'ph2-total': '2', 'spii': 'c3', 'spir': 'd3'},
    {'id': '*AF7', 'local-address': '192.0.2.50', 'remote-address': '198.51.100.50', 'state': 'established', 'side': 'responder', 'uptime': '3h43m45s', 'ph2-total': '2', 'spii': 'c4', 'spir': 'd4'},
]

ROS6_POLICIES = [
    {'id': '*FFFFFF', 'group': 'default', 'src-address': '::/0', 'dst-address': '::/0', 'protocol': 'all', 'template': 'true', 'disabled': 'false'},
    {'peer': 'peer-disabled', 'tunnel': 'true', 'src-address': '192.0.2.11/32', 'dst-address': '198.51.100.41/32', 'protocol': 'all', 'sa-src-address': '::', 'sa-dst-address': '::', 'ph2-count': '0', 'invalid': 'true', 'active': 'false', 'disabled': 'true'},
    {'peer': 'peer-idle', 'tunnel': 'true', 'src-address': '192.0.2.128/25', 'dst-address': '203.0.113.128/25', 'protocol': 'all', 'sa-src-address': '192.0.2.10', 'sa-dst-address': '203.0.113.20', 'ph2-count': '1', 'ph2-state': 'established', 'active': 'true', 'disabled': 'false'},
    {'peer': 'gre-peer-a', 'tunnel': 'false', 'src-address': '192.0.2.10/32', 'dst-address': '198.51.100.20/32', 'protocol': 'gre', 'ph2-count': '2', 'ph2-state': 'established', 'dynamic': 'true', 'active': 'true', 'disabled': 'false'},
    {'peer': 'gre-peer-e', 'tunnel': 'false', 'src-address': '192.0.2.10/32', 'dst-address': '203.0.113.5/32', 'protocol': 'gre', 'ph2-count': '4', 'ph2-state': 'established', 'dynamic': 'true', 'active': 'true', 'disabled': 'false'},
]
ROS6_INSTALLED_SAS = [
    {'src-address': '203.0.113.20', 'dst-address': '192.0.2.10', 'expires-in': '25m24s'},
    {'src-address': '192.0.2.10', 'dst-address': '203.0.113.20', 'expires-in': '25m24s'},
    {'src-address': '198.51.100.20', 'dst-address': '192.0.2.10', 'expires-in': '16m35s'},
    {'src-address': '198.51.100.20', 'dst-address': '192.0.2.10', 'expires-in': '16m36s'},
    {'src-address': '192.0.2.10', 'dst-address': '198.51.100.20', 'expires-in': '16m36s'},
    # NAT-T: addresses carry :4500; old pair dying, new pair mature
    {'src-address': '203.0.113.5:4500', 'dst-address': '192.0.2.10:4500', 'expires-in': '5m30s'},
    {'src-address': '203.0.113.5:4500', 'dst-address': '192.0.2.10:4500', 'expires-in': '29m30s'},
    {'src-address': '192.0.2.10:4500', 'dst-address': '203.0.113.5:4500', 'expires-in': '29m31s'},
    # RouterOS 7: an SA that has not seen traffic has no expires-in
    {'src-address': '192.0.2.10', 'dst-address': '203.0.113.99'},
]


def _router_entry():
    router_entry = Mock()
    router_entry.router_id = ROUTER_ID
    router_entry.config_entry.custom_labels = False
    return router_entry


def test_peer_sessions_count_per_state_and_skip_disabled_peers():
    result = IPSecStatusMetricsDataSource.peer_session_records(_router_entry(), ROS6_PEERS, ROS6_ACTIVE_PEERS)

    sessions = {(r['peer'], r['state']): r['sessions'] for r in result}
    assert sessions == {
        ('gre-peer-a', 'established'): 1,
        ('gre-peer-a', 'expired'): 1,
        ('peer-b', 'established'): 1,
        ('gre-peer-c', 'established'): 1,
        # enabled, but no session at all: reported as 0 established
        ('peer-idle', 'established'): 0,
    }
    idle = next(r for r in result if r['peer'] == 'peer-idle')
    assert idle == {**ROUTER_ID, 'peer': 'peer-idle', 'remote_address': '203.0.113.20', 'profile': 'profile-b', 'state': 'established', 'sessions': 0}


def test_peer_sessions_routeros7_simultaneous_sessions_are_counted_not_merged():
    result = IPSecStatusMetricsDataSource.peer_session_records(_router_entry(), ROS7_PEERS, ROS7_ACTIVE_PEERS)

    assert {(r['state'], r['sessions']) for r in result} == {('established', 2), ('expired', 2)}


def test_peer_sessions_shared_remote_address_resolved_by_local_address():
    peers = [
        {'name': 'via-a', 'address': '198.51.100.1/32', 'local-address': '192.0.2.10', 'profile': 'default', 'disabled': 'false'},
        {'name': 'via-b', 'address': '198.51.100.1/32', 'local-address': '192.0.2.20', 'profile': 'default', 'disabled': 'false'},
    ]
    active = [{'local-address': '192.0.2.20', 'remote-address': '198.51.100.1', 'state': 'established'}]

    result = IPSecStatusMetricsDataSource.peer_session_records(_router_entry(), peers, active)

    assert {(r['peer'], r['sessions']) for r in result} == {('via-a', 0), ('via-b', 1)}


def test_peer_sessions_match_subnet_and_any_address_peers_most_specific_first():
    peers = [
        {'name': 'dynamic-ip', 'address': '0.0.0.0/0', 'local-address': '', 'profile': 'default', 'disabled': 'false'},
        {'name': 'branch-net', 'address': '198.51.100.0/24', 'local-address': '', 'profile': 'default', 'disabled': 'false'},
        {'name': 'hq', 'address': '198.51.100.7/32', 'local-address': '', 'profile': 'default', 'disabled': 'false'},
    ]
    active = [
        {'remote-address': '198.51.100.7', 'state': 'established'},   # /32 beats /24 and /0
        {'remote-address': '198.51.100.9', 'state': 'established'},   # /24 beats /0
        {'remote-address': '203.0.113.5', 'state': 'established'},    # only /0 matches
        {'remote-address': '2001:db8::1', 'state': 'established'},    # IPv6: no IPv4 range matches
    ]

    result = IPSecStatusMetricsDataSource.peer_session_records(_router_entry(), peers, active)

    assert {r['peer']: r['sessions'] for r in result} == {'dynamic-ip': 1, 'branch-net': 1, 'hq': 1}


def test_peer_sessions_ambiguous_match_is_not_guessed():
    peers = [
        {'name': 'a', 'address': '198.51.100.1/32', 'profile': 'default', 'disabled': 'false'},
        {'name': 'b', 'address': '198.51.100.1/32', 'profile': 'default', 'disabled': 'false'},
    ]

    result = IPSecStatusMetricsDataSource.peer_session_records(
        _router_entry(), peers, [{'remote-address': '198.51.100.1', 'local-address': '192.0.2.1', 'state': 'established'}]
    )

    assert {r['peer']: r['sessions'] for r in result} == {'a': 0, 'b': 0}


def test_policy_records_skip_template_and_disabled():
    result = IPSecStatusMetricsDataSource.policy_records(_router_entry(), ROS6_POLICIES)

    assert [(r['peer'], r['ph2_sas'], r['ph2_established']) for r in result] == [
        ('peer-idle', 1, 1),
        ('gre-peer-a', 2, 1),
        ('gre-peer-e', 4, 1),
    ]
    assert result[0]['src_address'] == '192.0.2.128/25' and result[0]['protocol'] == 'all'


def test_policy_without_ph2_state_reports_not_established():
    policies = [{'peer': 'p', 'src-address': '192.0.2.1/32', 'dst-address': '198.51.100.1/32', 'protocol': 'gre', 'ph2-count': '0', 'invalid': 'true', 'disabled': 'false'}]

    result = IPSecStatusMetricsDataSource.policy_records(_router_entry(), policies)

    assert (result[0]['ph2_sas'], result[0]['ph2_established']) == (0, 0)


def test_sa_expiry_longest_lifetime_per_direction_tunnel_transport_and_natt():
    result = IPSecStatusMetricsDataSource.sa_expiry_records(_router_entry(), ROS6_POLICIES, ROS6_INSTALLED_SAS)

    expiry = {(r['peer'], r['direction']): r['expires_seconds'] for r in result}
    assert expiry == {
        # tunnel mode: matched on sa-src / sa-dst
        ('peer-idle', 'out'): 1524.0,
        ('peer-idle', 'in'): 1524.0,
        # transport mode: newest of two inbound SAs wins
        ('gre-peer-a', 'out'): 996.0,
        ('gre-peer-a', 'in'): 996.0,
        # NAT-T ports stripped; the newer SA, not the dying one
        ('gre-peer-e', 'out'): 1771.0,
        ('gre-peer-e', 'in'): 1770.0,
    }


def test_error_records_one_per_counter():
    statistics = [{'in-no-states': '29', 'out-no-states': '158235', 'out-state-expired': '0'}]

    result = IPSecStatusMetricsDataSource.error_records(_router_entry(), statistics)

    assert {r['counter']: r['count'] for r in result} == {'in_no_states': 29, 'out_no_states': 158235, 'out_state_expired': 0}


def test_resource_records_with_proplist_requests_only_those_fields():
    router_entry = _router_entry()
    resource = router_entry.api_connection.router_api.return_value.get_resource.return_value
    resource.call.return_value = [{'src-address': '192.0.2.10', 'dst-address': '198.51.100.20', 'expires-in': '16m36s'}]

    result = IPSecStatusMetricsDataSource.resource_records(router_entry, '/ip/ipsec/installed-sa', INSTALLED_SA_FIELDS)

    router_entry.api_connection.router_api.return_value.get_resource.assert_called_once_with('/ip/ipsec/installed-sa')
    resource.call.assert_called_once_with('print', {'.proplist': 'src-address,dst-address,expires-in'})
    resource.get.assert_not_called()
    assert result == resource.call.return_value


def test_resource_records_without_proplist_read_all_fields():
    router_entry = _router_entry()
    resource = router_entry.api_connection.router_api.return_value.get_resource.return_value
    resource.get.return_value = [{'in-no-states': '0'}]

    assert IPSecStatusMetricsDataSource.resource_records(router_entry, '/ip/ipsec/statistics') == [{'in-no-states': '0'}]
    resource.call.assert_not_called()


def test_resource_records_return_none_on_api_error():
    router_entry = _router_entry()
    router_entry.api_connection.router_api.return_value.get_resource.side_effect = Exception('boom')

    assert IPSecStatusMetricsDataSource.resource_records(router_entry, '/ip/ipsec/peer') is None
