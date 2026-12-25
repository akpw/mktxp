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

from mktxp.cli.config import MKTXPConfigKeys
from mktxp.cli.output.conn_stats_out import ConnectionsStatsOutput
from mktxp.collector.address_list_collector import AddressListCollector
from mktxp.collector.capsman_collector import CapsmanCollector
from mktxp.collector.connection_collector import IPConnectionCollector
from mktxp.collector.dhcp_collector import DHCPCollector
from mktxp.collector.dns_collector import DNSCollector
from mktxp.collector.firewall_collector import FirewallCollector
from mktxp.collector.pool_collector import PoolCollector
from mktxp.collector.route_collector import RouteCollector
from mktxp.datasource.base_ds import BaseDSProcessor
from mktxp.flow.router_entry import RouterEntryWirelessType


def _make_router_entry(custom_labels='env:prod, dc=eu-west'):
    entry = MagicMock()
    entry.router_name = 'Core-GW'
    entry.router_id = {
        MKTXPConfigKeys.ROUTERBOARD_NAME: 'Core-GW',
        MKTXPConfigKeys.ROUTERBOARD_ADDRESS: '192.0.2.1',
    }
    entry.config_entry.hostname = '192.0.2.1'
    entry.config_entry.custom_labels = custom_labels
    entry.config_entry.address_list = 'blocked'
    entry.config_entry.address_list_entries = True
    entry.config_entry.total_address_list_counts = True
    entry.config_entry.ipv6_address_list = None
    entry.config_entry.ipv6_address_list_entries = False
    entry.config_entry.ipv6_total_address_list_counts = False
    entry.config_entry.capsman = True
    entry.config_entry.capsman_clients = False
    entry.config_entry.dhcp = True
    entry.config_entry.dhcp_lease = False
    entry.config_entry.dns = True
    entry.config_entry.firewall = True
    entry.config_entry.ipv6_firewall = True
    entry.config_entry.pool = True
    entry.config_entry.ipv6_pool = True
    entry.config_entry.route = True
    entry.config_entry.ipv6_route = True
    entry.config_entry.connections = False
    entry.config_entry.connection_stats = True
    entry.config_entry.connection_stats_destinations = False
    entry.wireless_type = RouterEntryWirelessType.WIRELESS
    entry.capsman_entry = entry
    entry.dhcp_entry = entry
    entry.dhcp_records = None
    entry.dhcp_record.return_value = None
    return entry


def _assert_all_samples_have_labels(metrics, expected_labels):
    assert metrics, 'expected at least one metric family'
    sample_count = 0
    for family in metrics:
        for sample in family.samples:
            sample_count += 1
            for key, value in expected_labels.items():
                assert sample.labels.get(key) == value, (
                    f'{family.name} missing custom label {key}={value}: {sample.labels}'
                )
    assert sample_count > 0


def _assert_no_custom_labels(metrics, forbidden_keys=('env', 'dc')):
    assert metrics
    for family in metrics:
        for sample in family.samples:
            for key in forbidden_keys:
                assert key not in sample.labels, f'{family.name} unexpectedly has {key}'


def test_label_records_parses_custom_labels_once_and_does_not_mutate_inputs():
    entry = _make_router_entry('env:prod, dc=eu-west')
    inputs = [{'k': 1}, {'k': 2}, {'k': 3}]

    with patch.object(
        BaseDSProcessor, '_parse_custom_labels', wraps=BaseDSProcessor._parse_custom_labels
    ) as parse_spy:
        result = BaseDSProcessor.label_records(entry, inputs)

    assert parse_spy.call_count == 1
    assert len(result) == 3
    for raw, labeled in zip(inputs, result):
        assert MKTXPConfigKeys.ROUTERBOARD_NAME not in raw
        assert labeled[MKTXPConfigKeys.ROUTERBOARD_NAME] == 'Core-GW'
        assert labeled[MKTXPConfigKeys.ROUTERBOARD_ADDRESS] == '192.0.2.1'
        assert labeled[MKTXPConfigKeys.CUSTOM_LABELS_METADATA_ID] == {'env': 'prod', 'dc': 'eu-west'}
    # Each record gets its own dict copy so downstream mutation cannot bleed across records
    assert result[0][MKTXPConfigKeys.CUSTOM_LABELS_METADATA_ID] is not result[1][MKTXPConfigKeys.CUSTOM_LABELS_METADATA_ID]


def test_label_records_skips_metadata_when_add_router_id_is_false():
    entry = _make_router_entry('env:prod, dc=eu-west')
    result = BaseDSProcessor.label_records(entry, [{'src_address': '192.0.2.42'}], add_router_id=False)

    assert result == [{'src_address': '192.0.2.42'}]
    assert MKTXPConfigKeys.CUSTOM_LABELS_METADATA_ID not in result[0]


def test_trimmed_records_runs_translation_after_metadata_merge():
    entry = _make_router_entry('env:prod')
    seen_before_translate = []

    def capture(value):
        seen_before_translate.append(value)
        return f'translated:{value}'

    result = BaseDSProcessor.trimmed_records(
        entry,
        router_records=[{'foo': 'bar'}],
        metric_labels=['foo'],
        translation_table={MKTXPConfigKeys.ROUTERBOARD_NAME: capture},
    )
    assert seen_before_translate == ['Core-GW']
    assert result[0][MKTXPConfigKeys.ROUTERBOARD_NAME] == 'translated:Core-GW'


def test_cli_conn_stats_output_handles_custom_labels_without_error(capsys):
    entry = _make_router_entry('env:prod, dc=eu-west')
    api = entry.api_connection.router_api.return_value

    def get_resource(path):
        res = MagicMock()

        def call_side_effect(cmd, params=None):
            if params and 'count-only' in params:
                reply = MagicMock()
                reply.done_message = {'ret': '1'}
                return reply
            if path == '/ip/firewall/connection/':
                return [{'src-address': '192.0.2.42:54321'}]
            return []

        res.call.side_effect = call_side_effect
        return res

    api.get_resource.side_effect = get_resource
    ConnectionsStatsOutput.clients_summary(entry)
    captured = capsys.readouterr().out
    assert '192.0.2.42' in captured


def test_address_list_collector_propagates_custom_labels():
    entry = _make_router_entry()
    api = entry.api_connection.router_api.return_value
    resource = MagicMock()
    resource.get.return_value = [{'list': 'blocked', 'address': '198.51.100.10', 'timeout': '1h'}]
    resource.call.return_value.done_message = {'ret': '4'}
    api.get_resource.return_value = resource

    # Entries enabled (in-memory selected count + global count)
    metrics_with_entries = list(AddressListCollector.collect(entry))
    names = {m.name for m in metrics_with_entries}
    assert 'mktxp_firewall_address_list_selected_count' in names
    assert 'mktxp_firewall_address_list_all_count' in names
    _assert_all_samples_have_labels(metrics_with_entries, {'env': 'prod', 'dc': 'eu-west'})

    # Count-only selected mode
    entry.config_entry.address_list_entries = False
    metrics_count_only = list(AddressListCollector.collect(entry))
    assert any(m.name == 'mktxp_firewall_address_list_selected_count' for m in metrics_count_only)
    _assert_all_samples_have_labels(metrics_count_only, {'env': 'prod', 'dc': 'eu-west'})


def test_capsman_registration_counts_propagate_custom_labels():
    entry = _make_router_entry()
    api = entry.api_connection.router_api.return_value

    def get_resource(path):
        res = MagicMock()
        if path == '/caps-man/remote-cap':
            res.get.return_value = []
        elif path == '/caps-man/registration-table':
            res.get.return_value = [{'interface': 'ap1-5g', 'mac-address': '02:00:00:00:00:01'}]
        else:
            res.get.return_value = []
        return res

    api.get_resource.side_effect = get_resource
    metrics = list(CapsmanCollector.collect(entry))
    assert any(m.name == 'mktxp_capsman_registrations_count' for m in metrics)
    _assert_all_samples_have_labels(metrics, {'env': 'prod', 'dc': 'eu-west'})


def test_dhcp_active_count_propagates_custom_labels():
    entry = _make_router_entry()
    api = entry.api_connection.router_api.return_value
    api.get_resource.return_value.call.return_value = [
        {'server': 'lan-dhcp', 'address': '192.0.2.50', 'mac-address': '02:00:00:00:00:02', 'status': 'bound'}
    ]

    metrics = list(DHCPCollector.collect(entry))
    assert any(m.name == 'mktxp_dhcp_lease_active_count' for m in metrics)
    _assert_all_samples_have_labels(metrics, {'env': 'prod', 'dc': 'eu-west'})


def test_dns_info_propagates_custom_labels():
    entry = _make_router_entry()
    api = entry.api_connection.router_api.return_value
    api.get_resource.return_value.get.return_value = [{'cache-size': '2048', 'cache-used': '512'}]

    metrics = list(DNSCollector.collect(entry))
    assert any(m.name == 'mktxp_dns_info' for m in metrics)
    _assert_all_samples_have_labels(metrics, {'env': 'prod', 'dc': 'eu-west'})


def test_firewall_collector_propagates_custom_labels():
    entry = _make_router_entry()
    api = entry.api_connection.router_api.return_value
    api.get_resource.return_value.call.return_value = [
        {'chain': 'forward', 'action': 'accept', 'bytes': '1024', 'comment': 'allow', 'log': 'false'}
    ]

    metrics = list(FirewallCollector.collect(entry))
    names = {m.name for m in metrics}
    assert 'mktxp_firewall_filter' in names
    assert 'mktxp_firewall_filter_ipv6' in names
    _assert_all_samples_have_labels(metrics, {'env': 'prod', 'dc': 'eu-west'})


def test_pool_collector_propagates_custom_labels():
    entry = _make_router_entry()
    api = entry.api_connection.router_api.return_value

    def get_resource(path):
        res = MagicMock()
        if path.endswith('/used'):
            res.get.return_value = [{'pool': 'lan-pool'}]
        else:
            res.get.return_value = [{'name': 'lan-pool', 'ranges': '192.0.2.10-192.0.2.20'}]
        return res

    api.get_resource.side_effect = get_resource
    metrics = list(PoolCollector.collect(entry))
    names = {m.name for m in metrics}
    assert {'mktxp_ip_pool_used', 'mktxp_ip_pool_total', 'mktxp_ip_pool_used_ipv6', 'mktxp_ip_pool_total_ipv6'} <= names
    _assert_all_samples_have_labels(metrics, {'env': 'prod', 'dc': 'eu-west'})


def test_route_collector_propagates_custom_labels():
    entry = _make_router_entry()
    api = entry.api_connection.router_api.return_value
    res = MagicMock()
    res.call.return_value.done_message = {'ret': '3'}
    api.get_resource.return_value = res

    metrics = list(RouteCollector.collect(entry))
    names = {m.name for m in metrics}
    assert {'mktxp_routes_total_routes', 'mktxp_routes_protocol_count', 'mktxp_routes_total_routes_ipv6'} <= names
    _assert_all_samples_have_labels(metrics, {'env': 'prod', 'dc': 'eu-west'})


def test_connection_stats_propagates_custom_labels():
    entry = _make_router_entry()
    api = entry.api_connection.router_api.return_value

    def get_resource(path):
        res = MagicMock()

        def call_side_effect(cmd, params=None):
            if params and 'count-only' in params:
                reply = MagicMock()
                reply.done_message = {'ret': '1'}
                return reply
            if path == '/ip/firewall/connection/':
                return [{'src-address': '192.0.2.42:54321'}]
            return []

        res.call.side_effect = call_side_effect
        return res

    api.get_resource.side_effect = get_resource
    metrics = list(IPConnectionCollector.collect(entry))
    assert any(m.name == 'mktxp_connection_stats' for m in metrics)
    _assert_all_samples_have_labels(metrics, {'env': 'prod', 'dc': 'eu-west'})


def test_collectors_omit_extra_labels_when_custom_labels_unset():
    entry = _make_router_entry(custom_labels=None)
    api = entry.api_connection.router_api.return_value
    res = MagicMock()
    res.get.return_value = [{'cache-size': '2048', 'cache-used': '512'}]
    res.call.return_value.done_message = {'ret': '2'}
    api.get_resource.return_value = res

    _assert_no_custom_labels(list(DNSCollector.collect(entry)))
    _assert_no_custom_labels(list(RouteCollector.collect(entry)))
