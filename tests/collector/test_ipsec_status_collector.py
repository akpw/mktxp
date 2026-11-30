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
from prometheus_client.openmetrics.exposition import generate_latest
from prometheus_client.openmetrics.parser import text_string_to_metric_families

from mktxp.collector.ipsec_collector import IPSecCollector
from mktxp.collector.ipsec_status_collector import IPSecStatusCollector
from mktxp.datasource.ipsec_status_ds import PEER_FIELDS, INSTALLED_SA_FIELDS


ROUTER_ID = {
    'routerboard_name': 'router-a',
    'routerboard_address': '192.0.2.1',
}

ACTIVE_PEERS = [
    {'local-address': '192.0.2.50', 'remote-address': '198.51.100.50', 'state': 'established', 'uptime': '3h43m45s',
     'last-seen': '32s', 'ph2-total': '2', 'spii': 'c3', 'spir': 'd3', 'rx-bytes': '27640', 'tx-bytes': '26408',
     'rx-packets': '477', 'tx-packets': '455', 'responder': 'false', 'natt-peer': 'false', 'comment': 'gre-peer-d'},
    {'local-address': '192.0.2.50', 'remote-address': '198.51.100.50', 'state': 'established', 'uptime': '3h43m45s',
     'last-seen': '31s', 'ph2-total': '2', 'spii': 'c4', 'spir': 'd4', 'responder': 'true', 'natt-peer': 'false', 'comment': 'gre-peer-d'},
    {'local-address': '192.0.2.50', 'remote-address': '198.51.100.50', 'state': 'expired', 'last-seen': '38s',
     'spii': 'c1', 'spir': 'd1', 'comment': 'gre-peer-d'},
]
STATUS_RESOURCES = {
    '/ip/ipsec/peer': [
        {'name': 'gre-peer-d', 'address': '198.51.100.50/32', 'local-address': '192.0.2.50', 'profile': 'default', 'disabled': 'false'},
    ],
    '/ip/ipsec/policy': [
        {'peer': 'gre-peer-d', 'src-address': '192.0.2.50/32', 'dst-address': '198.51.100.50/32', 'protocol': 'gre', 'ph2-count': '4', 'ph2-state': 'established', 'disabled': 'false'},
    ],
    '/ip/ipsec/installed-sa': [
        {'src-address': '198.51.100.50', 'dst-address': '192.0.2.50', 'expires-in': '24m52s'},
        {'src-address': '192.0.2.50', 'dst-address': '198.51.100.50', 'expires-in': '24m52s'},
    ],
    '/ip/ipsec/statistics': [
        {'in-no-states': '29', 'out-no-states': '158235'},
    ],
}
STATUS_METRICS = [
    'mktxp_ipsec_peer_ike_sessions',
    'mktxp_ipsec_policy_ph2_sas',
    'mktxp_ipsec_policy_ph2_established',
    'mktxp_ipsec_policy_sa_expires_seconds',
    'mktxp_ipsec_errors',
]


def _router_entry(ipsec=True, ipsec_status=True, active_peers_response=None):
    router_entry = Mock()
    router_entry.config_entry.ipsec = ipsec
    router_entry.config_entry.ipsec_status = ipsec_status
    router_entry.config_entry.custom_labels = False
    router_entry.config_entry.interface_name_format = 'name'
    router_entry.router_id = ROUTER_ID
    resource = router_entry.api_connection.router_api.return_value.get_resource.return_value
    if isinstance(active_peers_response, Exception):
        resource.call.side_effect = active_peers_response
    else:
        resource.call.return_value = [dict(r) for r in (active_peers_response or [])]
    return router_entry


def _status_reads(resources):
    return patch(
        'mktxp.collector.ipsec_status_collector.IPSecStatusMetricsDataSource.resource_records',
        side_effect=lambda entry, path, proplist=None: resources[path],
    )


def _active_peer_reads(router_entry):
    get_resource = router_entry.api_connection.router_api.return_value.get_resource
    return [c for c in get_resource.call_args_list if c.args == ('/ip/ipsec/active-peers',)]


def test_status_collector_exports_all_families():
    with _status_reads(STATUS_RESOURCES):
        metrics = list(IPSecStatusCollector.collect(_router_entry(), ACTIVE_PEERS))

    assert [metric.name for metric in metrics] == STATUS_METRICS
    sessions = {sample.labels['state']: float(sample.value) for sample in metrics[0].samples}
    assert sessions == {'established': 2, 'expired': 1}
    assert {sample.labels['direction'] for sample in metrics[3].samples} == {'in', 'out'}
    assert float(metrics[3].samples[0].value) == 1492
    errors = {sample.labels['counter']: float(sample.value) for sample in metrics[4].samples}
    assert errors == {'in_no_states': 29, 'out_no_states': 158235}


def test_status_collector_reads_key_menus_with_limited_fields():
    with _status_reads(STATUS_RESOURCES) as resource_records:
        list(IPSecStatusCollector.collect(_router_entry(), ACTIVE_PEERS))

    proplists = {c.args[1]: (c.args[2] if len(c.args) > 2 else None) for c in resource_records.call_args_list}
    assert proplists == {
        '/ip/ipsec/peer': PEER_FIELDS,
        '/ip/ipsec/policy': None,
        '/ip/ipsec/installed-sa': INSTALLED_SA_FIELDS,
        '/ip/ipsec/statistics': None,
    }


def test_status_collector_output_is_valid_openmetrics():
    with _status_reads(STATUS_RESOURCES):
        metrics = list(IPSecStatusCollector.collect(_router_entry(), ACTIVE_PEERS))

    class StaticCollector:
        def collect(self):
            return metrics

    registry = CollectorRegistry()
    registry.register(StaticCollector())
    families = [family.name for family in text_string_to_metric_families(generate_latest(registry).decode())]
    assert len(families) == len(set(families))


def test_status_collector_skips_sessions_when_active_peers_read_failed():
    # a failed read must not make every configured peer look down
    with _status_reads(STATUS_RESOURCES):
        metrics = list(IPSecStatusCollector.collect(_router_entry(), None))

    names = [metric.name for metric in metrics]
    assert 'mktxp_ipsec_peer_ike_sessions' not in names
    assert 'mktxp_ipsec_policy_ph2_established' in names


def test_ipsec_collector_without_ipsec_status_reads_only_active_peers():
    router_entry = _router_entry(ipsec_status=False, active_peers_response=ACTIVE_PEERS)

    with _status_reads(STATUS_RESOURCES) as resource_records:
        metrics = list(IPSecCollector.collect(router_entry))

    resource_records.assert_not_called()
    assert len(_active_peer_reads(router_entry)) == 1
    names = [metric.name for metric in metrics]
    assert 'mktxp_ipsec_peer_state' in names
    assert not set(STATUS_METRICS) & set(names)


def test_ipsec_collector_with_ipsec_status_shares_one_active_peers_read():
    router_entry = _router_entry(active_peers_response=ACTIVE_PEERS)

    with _status_reads(STATUS_RESOURCES):
        metrics = list(IPSecCollector.collect(router_entry))

    assert len(_active_peer_reads(router_entry)) == 1
    names = [metric.name for metric in metrics]
    assert 'mktxp_ipsec_peer_state' in names
    assert [name for name in names if name in STATUS_METRICS] == STATUS_METRICS


def test_ipsec_collector_status_metrics_when_no_peer_is_active():
    router_entry = _router_entry(active_peers_response=[])

    with _status_reads(STATUS_RESOURCES):
        metrics = list(IPSecCollector.collect(router_entry))

    names = [metric.name for metric in metrics]
    assert 'mktxp_ipsec_peer_state' not in names
    sessions = next(m for m in metrics if m.name == 'mktxp_ipsec_peer_ike_sessions')
    assert [(s.labels['peer'], s.labels['state'], float(s.value)) for s in sessions.samples] == [('gre-peer-d', 'established', 0)]


def test_ipsec_collector_failed_active_peers_read_is_not_retried():
    router_entry = _router_entry(active_peers_response=Exception('connection lost'))

    with _status_reads(STATUS_RESOURCES):
        metrics = list(IPSecCollector.collect(router_entry))

    assert len(_active_peer_reads(router_entry)) == 1
    names = [metric.name for metric in metrics]
    assert 'mktxp_ipsec_peer_ike_sessions' not in names
    assert 'mktxp_ipsec_policy_ph2_established' in names


def test_ipsec_status_needs_ipsec():
    router_entry = _router_entry(ipsec=False, active_peers_response=ACTIVE_PEERS)

    with _status_reads(STATUS_RESOURCES) as resource_records:
        assert list(IPSecCollector.collect(router_entry)) == []

    resource_records.assert_not_called()
    assert _active_peer_reads(router_entry) == []
