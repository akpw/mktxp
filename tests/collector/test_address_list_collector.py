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
from unittest.mock import MagicMock, call
from collections import defaultdict
from mktxp.collector.address_list_collector import AddressListCollector
from mktxp.cli.config import config_handler, MKTXPConfigKeys

@pytest.mark.parametrize("address_list_config, ipv6_address_list_config", [
    ("MyList, AnotherList", "AnotherList"),
    (["MyList", "AnotherList"], ["AnotherList"]),
    ("MyList,, ", None),
    (None, "AnotherList"),
    ("None", "None"),
    (None, None)
])
def test_address_list_collector(address_list_config, ipv6_address_list_config):
    """
    Verifies that AddressListCollector processes the address list data correctly.
    """
    config_handler()
    # Mocking the router_entry and its components
    mock_router_entry = MagicMock()
    mock_router_entry.config_entry.address_list = address_list_config
    mock_router_entry.config_entry.ipv6_address_list = ipv6_address_list_config
    mock_router_entry.router_name = "TestRouter"
    mock_router_entry.config_entry.hostname = "testhost"
    mock_router_entry.api_connection = MagicMock()
    mock_router_entry.router_id = {
        MKTXPConfigKeys.ROUTERBOARD_NAME: 'test_router',
        MKTXPConfigKeys.ROUTERBOARD_ADDRESS: '1.2.3.4'
    }

    # Mock the API call & responses
    mock_api = MagicMock()
    mock_router_entry.api_connection.router_api.return_value = mock_api
    
    ip_response = [
        {'list': 'MyList', 'address': '192.168.1.1', 'dynamic': 'false', 'timeout': '0s', 'disabled': 'false', 'comment': ''},
        {'list': 'MyList', 'address': '192.168.1.2', 'dynamic': 'true', 'timeout': '1d2h3m4s', 'disabled': 'false', 'comment': 'dynamic entry'},
        {'list': 'AnotherList', 'address': '10.0.0.1', 'dynamic': 'false', 'timeout': None, 'disabled': 'false', 'comment': ''}
    ]
    ipv6_response = [
        {'list': 'AnotherList', 'address': '::1', 'dynamic': 'false', 'timeout': '0s', 'disabled': 'true', 'comment': ''}
    ]

    def get_resource_side_effect(path):
        mock_resource = MagicMock()
        response_data = ip_response if path == '/ip/firewall/address-list' else ipv6_response

        def get_side_effect(list=None):
            return [r for r in response_data if r.get('list') == list]
        mock_resource.get.side_effect = get_side_effect

        def call_side_effect(command, params, query):
            assert command == 'print'
            assert params == {'count-only': ''}
            
            filtered_response = response_data
            if 'list' in query:
                filtered_response = [r for r in filtered_response if r.get('list') == query['list']]
            if 'dynamic' in query:
                is_dynamic = query['dynamic'] == 'yes'
                filtered_response = [r for r in filtered_response if (r.get('dynamic') == 'true') == is_dynamic]

            return MagicMock(done_message={'ret': str(len(filtered_response))})
        mock_resource.call.side_effect = call_side_effect
        
        return mock_resource

    mock_api.get_resource.side_effect = get_resource_side_effect

    # Test the method of focus
    metrics = list(AddressListCollector.collect(mock_router_entry))
    
    # Restore the original _get_list_names to use in the test assertions
    original_get_list_names = AddressListCollector._get_list_names
    AddressListCollector._get_list_names = lambda v: [n.strip() for n in v.split(',')] if isinstance(v, str) and v.lower() != 'none' else v if isinstance(v, list) else []

    ipv4_lists = AddressListCollector._get_list_names(address_list_config)
    ipv6_lists = AddressListCollector._get_list_names(ipv6_address_list_config)

    # Clean up empty strings from the list of names for correct sample count
    ipv4_lists_cleaned = [name for name in ipv4_lists if name] if ipv4_lists else []
    ipv6_lists_cleaned = [name for name in ipv6_lists if name] if ipv6_lists else []

    AddressListCollector._get_list_names = original_get_list_names

    expected_metrics_count = 0
    if ipv4_lists_cleaned:
        expected_metrics_count += 1  # info metric
        expected_metrics_count += 1  # all lists count
        expected_metrics_count += 1  # selected lists count
        
    if ipv6_lists_cleaned:
        expected_metrics_count += 1  # info metric
        expected_metrics_count += 1  # all lists count
        expected_metrics_count += 1  # selected lists count
        
    assert len(metrics) == expected_metrics_count

    if ipv4_lists_cleaned:
        _assert_metrics_for_ip_version(metrics, 'ip', ipv4_lists_cleaned, ip_response)

    if ipv6_lists_cleaned:
        _assert_metrics_for_ip_version(metrics, 'ipv6', ipv6_lists_cleaned, ipv6_response)


def _assert_metrics_for_ip_version(metrics, ip_version, lists_cleaned, response):
    ipv6_suffix = '_ipv6' if ip_version == 'ipv6' else ''

    # Assert info metric
    info_metric = next((m for m in metrics if m.name == f'mktxp_firewall_address_list{ipv6_suffix}'), None)
    assert info_metric is not None
    expected_info_samples = len([r for r in response if r['list'] in lists_cleaned])
    assert len(info_metric.samples) == expected_info_samples

    # Assert all lists counts
    all_counts_metric = next((m for m in metrics if m.name == f'mktxp_firewall_address_list_all_count{ipv6_suffix}'), None)
    assert all_counts_metric is not None
    assert len(all_counts_metric.samples) == 3 # total, dynamic, static
    for sample in all_counts_metric.samples:
        count_type = sample.labels['count_type']
        is_dynamic = count_type == 'dynamic'
        expected_count = len([r for r in response if (r.get('dynamic') == 'true') == is_dynamic]) if count_type != 'total' else len(response)
        assert sample.value == expected_count

    # Assert selected lists counts
    selected_counts_metric = next((m for m in metrics if m.name == f'mktxp_firewall_address_list_selected_count{ipv6_suffix}'), None)
    assert selected_counts_metric is not None
    assert len(selected_counts_metric.samples) == len(lists_cleaned)
    for sample in selected_counts_metric.samples:
        list_name = sample.labels['list']
        expected_count = len([r for r in response if r['list'] == list_name])
        assert sample.value == expected_count


def test_address_list_collector_counts_disabled():
    """Verify that when total_address_list_counts is False, all_count metric is skipped while selected counts still work."""
    config_handler()
    mock_router_entry = MagicMock()
    mock_router_entry.config_entry.address_list = "MyList"
    mock_router_entry.config_entry.total_address_list_counts = False
    mock_router_entry.config_entry.ipv6_address_list = None
    mock_router_entry.router_name = "TestRouter"
    mock_router_entry.config_entry.hostname = "testhost"
    mock_router_entry.api_connection = MagicMock()
    mock_router_entry.router_id = {
        MKTXPConfigKeys.ROUTERBOARD_NAME: 'test_router',
        MKTXPConfigKeys.ROUTERBOARD_ADDRESS: '1.2.3.4'
    }

    mock_api = MagicMock()
    mock_router_entry.api_connection.router_api.return_value = mock_api
    mock_resource = MagicMock()
    mock_resource.get.return_value = [
        {'list': 'MyList', 'address': '192.168.1.1', 'dynamic': 'false', 'timeout': '0s', 'disabled': 'false', 'comment': ''}
    ]
    mock_api.get_resource.return_value = mock_resource

    metrics = list(AddressListCollector.collect(mock_router_entry))
    metric_names = [m.name for m in metrics]

    assert 'mktxp_firewall_address_list' in metric_names
    assert 'mktxp_firewall_address_list_selected_count' in metric_names
    assert 'mktxp_firewall_address_list_all_count' not in metric_names


def test_address_list_collector_entries_disabled():
    """Verify that when address_list_entries is False, individual address metrics are skipped
    while selected counts are collected via count-only queries without calling resource.get."""
    config_handler()
    mock_router_entry = MagicMock()
    mock_router_entry.config_entry.address_list = "MyList, AnotherList"
    mock_router_entry.config_entry.address_list_entries = False
    mock_router_entry.config_entry.total_address_list_counts = True
    mock_router_entry.config_entry.ipv6_address_list = None
    mock_router_entry.router_name = "TestRouter"
    mock_router_entry.config_entry.hostname = "testhost"
    mock_router_entry.api_connection = MagicMock()
    mock_router_entry.router_id = {
        MKTXPConfigKeys.ROUTERBOARD_NAME: 'test_router',
        MKTXPConfigKeys.ROUTERBOARD_ADDRESS: '1.2.3.4'
    }

    mock_api = MagicMock()
    mock_router_entry.api_connection.router_api.return_value = mock_api
    mock_resource = MagicMock()
    # get should NOT be called because individual records are bypassed
    mock_resource.get.side_effect = AssertionError("resource.get() should not be called when address_list_entries=False")

    ip_response = [
        {'list': 'MyList', 'address': '192.168.1.1', 'dynamic': 'false'},
        {'list': 'MyList', 'address': '192.168.1.2', 'dynamic': 'true'},
        {'list': 'AnotherList', 'address': '10.0.0.1', 'dynamic': 'false'}
    ]

    def call_side_effect(command, params, query):
        assert command == 'print'
        assert params == {'count-only': ''}
        filtered = ip_response
        if 'list' in query:
            filtered = [r for r in filtered if r.get('list') == query['list']]
        if 'dynamic' in query:
            is_dyn = query['dynamic'] == 'yes'
            filtered = [r for r in filtered if (r.get('dynamic') == 'true') == is_dyn]
        return MagicMock(done_message={'ret': str(len(filtered))})

    mock_resource.call.side_effect = call_side_effect
    mock_api.get_resource.return_value = mock_resource

    metrics = list(AddressListCollector.collect(mock_router_entry))
    metric_names = [m.name for m in metrics]

    assert 'mktxp_firewall_address_list' not in metric_names
    assert 'mktxp_firewall_address_list_selected_count' in metric_names
    assert 'mktxp_firewall_address_list_all_count' in metric_names

    selected_metric = next(m for m in metrics if m.name == 'mktxp_firewall_address_list_selected_count')
    samples = {s.labels['list']: s.value for s in selected_metric.samples}
    assert samples == {'MyList': 2, 'AnotherList': 1}


def test_address_list_collector_ipv6_entries_disabled():
    """Verify that when ipv6_address_list_entries is False, individual IPv6 address metrics are skipped
    while selected counts are collected via count-only queries."""
    config_handler()
    mock_router_entry = MagicMock()
    mock_router_entry.config_entry.address_list = None
    mock_router_entry.config_entry.ipv6_address_list = "IPv6List"
    mock_router_entry.config_entry.ipv6_address_list_entries = False
    mock_router_entry.config_entry.ipv6_total_address_list_counts = False
    mock_router_entry.router_name = "TestRouter"
    mock_router_entry.config_entry.hostname = "testhost"
    mock_router_entry.api_connection = MagicMock()
    mock_router_entry.router_id = {
        MKTXPConfigKeys.ROUTERBOARD_NAME: 'test_router',
        MKTXPConfigKeys.ROUTERBOARD_ADDRESS: '1.2.3.4'
    }

    mock_api = MagicMock()
    mock_router_entry.api_connection.router_api.return_value = mock_api
    mock_resource = MagicMock()
    mock_resource.get.side_effect = AssertionError("resource.get() should not be called when ipv6_address_list_entries=False")

    ipv6_response = [
        {'list': 'IPv6List', 'address': '::1', 'dynamic': 'false'}
    ]

    def call_side_effect(command, params, query):
        assert command == 'print'
        assert params == {'count-only': ''}
        filtered = ipv6_response
        if 'list' in query:
            filtered = [r for r in filtered if r.get('list') == query['list']]
        return MagicMock(done_message={'ret': str(len(filtered))})

    mock_resource.call.side_effect = call_side_effect
    mock_api.get_resource.return_value = mock_resource

    metrics = list(AddressListCollector.collect(mock_router_entry))
    metric_names = [m.name for m in metrics]

    assert 'mktxp_firewall_address_list_ipv6' not in metric_names
    assert 'mktxp_firewall_address_list_all_count_ipv6' not in metric_names
    assert 'mktxp_firewall_address_list_selected_count_ipv6' in metric_names

    selected_metric = next(m for m in metrics if m.name == 'mktxp_firewall_address_list_selected_count_ipv6')
    samples = {s.labels['list']: s.value for s in selected_metric.samples}
    assert samples == {'IPv6List': 1}


def test_address_list_collector_entries_and_counts_disabled():
    """Verify that when both address_list_entries and total_address_list_counts are False,
    only selected list counts are emitted."""
    config_handler()
    mock_router_entry = MagicMock()
    mock_router_entry.config_entry.address_list = "DropList"
    mock_router_entry.config_entry.address_list_entries = False
    mock_router_entry.config_entry.total_address_list_counts = False
    mock_router_entry.config_entry.ipv6_address_list = None
    mock_router_entry.router_name = "TestRouter"
    mock_router_entry.config_entry.hostname = "testhost"
    mock_router_entry.api_connection = MagicMock()
    mock_router_entry.router_id = {
        MKTXPConfigKeys.ROUTERBOARD_NAME: 'test_router',
        MKTXPConfigKeys.ROUTERBOARD_ADDRESS: '1.2.3.4'
    }

    mock_api = MagicMock()
    mock_router_entry.api_connection.router_api.return_value = mock_api
    mock_resource = MagicMock()
    mock_resource.call.return_value = MagicMock(done_message={'ret': '42'})
    mock_api.get_resource.return_value = mock_resource

    metrics = list(AddressListCollector.collect(mock_router_entry))
    metric_names = [m.name for m in metrics]

    assert metric_names == ['mktxp_firewall_address_list_selected_count']
    assert metrics[0].samples[0].labels['list'] == 'DropList'
    assert metrics[0].samples[0].value == 42




def test_address_list_collector_parses_standalone_millisecond_timeouts():
    router_entry = MagicMock()
    router_entry.router_name = 'router-a'
    router_entry.config_entry.hostname = '192.0.2.1'
    router_entry.config_entry.custom_labels = None
    router_entry.config_entry.address_list = 'blocked'
    router_entry.config_entry.address_list_entries = True
    router_entry.config_entry.total_address_list_counts = False
    router_entry.config_entry.ipv6_address_list = 'blocked6'
    router_entry.config_entry.ipv6_address_list_entries = True
    router_entry.config_entry.ipv6_total_address_list_counts = False
    router_entry.router_id = {
        MKTXPConfigKeys.ROUTERBOARD_NAME: 'router-a',
        MKTXPConfigKeys.ROUTERBOARD_ADDRESS: '192.0.2.1',
    }
    router_entry.api_connection.router_api.return_value.get_resource.return_value.get.side_effect = [
        [
            {'list': 'blocked', 'address': '198.51.100.1', 'timeout': '10ms'},
            {'list': 'blocked', 'address': '198.51.100.2', 'timeout': '90ms'},
        ],
        [
            {'list': 'blocked6', 'address': '2001:db8::1', 'timeout': '420ms'},
        ],
    ]

    metrics = {m.name: m.samples for m in AddressListCollector.collect(router_entry)}
    v4_timeouts = {s.labels['address']: s.value for s in metrics['mktxp_firewall_address_list']}
    v6_timeouts = {s.labels['address']: s.value for s in metrics['mktxp_firewall_address_list_ipv6']}

    assert v4_timeouts == {'198.51.100.1': pytest.approx(10.0), '198.51.100.2': pytest.approx(90.0)}
    assert v6_timeouts == {'2001:db8::1': pytest.approx(420.0)}


@pytest.mark.parametrize("ip_version", ["ip", "ipv6"])
def test_address_list_entry_mode_omits_failed_lists_and_preserves_partial_results(ip_version):
    ipv6_suffix = "_ipv6" if ip_version == "ipv6" else ""
    router_entry = MagicMock()
    router_entry.router_name = 'router-a'
    router_entry.config_entry.hostname = '192.0.2.1'
    router_entry.config_entry.custom_labels = None
    router_entry.config_entry.address_list = 'good, broken, empty' if ip_version == 'ip' else None
    router_entry.config_entry.address_list_entries = True
    router_entry.config_entry.total_address_list_counts = False
    router_entry.config_entry.ipv6_address_list = 'good, broken, empty' if ip_version == 'ipv6' else None
    router_entry.config_entry.ipv6_address_list_entries = True
    router_entry.config_entry.ipv6_total_address_list_counts = False
    router_entry.router_id = {
        MKTXPConfigKeys.ROUTERBOARD_NAME: 'router-a',
        MKTXPConfigKeys.ROUTERBOARD_ADDRESS: '192.0.2.1',
    }

    sample_addr = '2001:db8::1' if ip_version == 'ipv6' else '198.51.100.1'

    def get_side_effect(list=None):
        if list == 'good':
            return [{'list': 'good', 'address': sample_addr, 'timeout': '30s'}]
        if list == 'broken':
            raise RuntimeError('API read timeout')
        if list == 'empty':
            return []
        return []

    router_entry.api_connection.router_api.return_value.get_resource.return_value.get.side_effect = get_side_effect

    metrics = {m.name: m.samples for m in AddressListCollector.collect(router_entry)}
    entry_metric = f'mktxp_firewall_address_list{ipv6_suffix}'
    count_metric = f'mktxp_firewall_address_list_selected_count{ipv6_suffix}'

    # 'good' entries preserved; 'broken' omitted; 'empty' genuinely reports 0
    assert [s.labels['address'] for s in metrics[entry_metric]] == [sample_addr]
    counts = {s.labels['list']: s.value for s in metrics[count_metric]}
    assert counts == {'good': 1, 'empty': 0}
    assert 'broken' not in counts


@pytest.mark.parametrize("ip_version", ["ip", "ipv6"])
def test_address_list_entry_mode_total_failure_emits_no_false_zeros(ip_version):
    router_entry = MagicMock()
    router_entry.router_name = 'router-a'
    router_entry.config_entry.hostname = '192.0.2.1'
    router_entry.config_entry.custom_labels = None
    router_entry.config_entry.address_list = 'list-a, list-b' if ip_version == 'ip' else None
    router_entry.config_entry.address_list_entries = True
    router_entry.config_entry.total_address_list_counts = False
    router_entry.config_entry.ipv6_address_list = 'list-a, list-b' if ip_version == 'ipv6' else None
    router_entry.config_entry.ipv6_address_list_entries = True
    router_entry.config_entry.ipv6_total_address_list_counts = False
    router_entry.router_id = {
        MKTXPConfigKeys.ROUTERBOARD_NAME: 'router-a',
        MKTXPConfigKeys.ROUTERBOARD_ADDRESS: '192.0.2.1',
    }
    router_entry.api_connection.router_api.return_value.get_resource.return_value.get.side_effect = RuntimeError('connection dropped')

    metrics = list(AddressListCollector.collect(router_entry))
    assert metrics == []


def test_address_list_entry_mode_continues_on_timeout_and_breaks_on_connection_error():
    router_entry = MagicMock()
    router_entry.router_name = 'router-a'
    router_entry.config_entry.hostname = '192.0.2.1'
    router_entry.config_entry.custom_labels = None
    router_entry.config_entry.address_list = 'timeout_list, none_list, ok_list, conn_fail, never_reached'
    router_entry.config_entry.address_list_entries = True
    router_entry.config_entry.total_address_list_counts = False
    router_entry.config_entry.ipv6_address_list = None
    router_entry.config_entry.ipv6_total_address_list_counts = False
    router_entry.router_id = {
        MKTXPConfigKeys.ROUTERBOARD_NAME: 'router-a',
        MKTXPConfigKeys.ROUTERBOARD_ADDRESS: '192.0.2.1',
    }

    calls = []

    def get_side_effect(list=None):
        calls.append(list)
        if list == 'timeout_list':
            raise TimeoutError('large list timed out')
        if list == 'none_list':
            return None
        if list == 'ok_list':
            return [{'list': 'ok_list', 'address': '198.51.100.5', 'timeout': '10s'}]
        if list == 'conn_fail':
            raise ConnectionResetError('connection reset by peer')
        return []

    router_entry.api_connection.router_api.return_value.get_resource.return_value.get.side_effect = get_side_effect

    metrics = {m.name: m.samples for m in AddressListCollector.collect(router_entry)}
    counts = {s.labels['list']: s.value for s in metrics['mktxp_firewall_address_list_selected_count']}

    assert calls == ['timeout_list', 'none_list', 'ok_list', 'conn_fail']
    assert counts == {'ok_list': 1}


def test_address_list_entry_mode_get_resource_failure_emits_no_false_zeros():
    router_entry = MagicMock()
    router_entry.router_name = 'router-a'
    router_entry.config_entry.hostname = '192.0.2.1'
    router_entry.config_entry.custom_labels = None
    router_entry.config_entry.address_list = 'list-a'
    router_entry.config_entry.address_list_entries = True
    router_entry.config_entry.total_address_list_counts = False
    router_entry.config_entry.ipv6_address_list = None
    router_entry.config_entry.ipv6_total_address_list_counts = False
    router_entry.router_id = {
        MKTXPConfigKeys.ROUTERBOARD_NAME: 'router-a',
        MKTXPConfigKeys.ROUTERBOARD_ADDRESS: '192.0.2.1',
    }
    router_entry.api_connection.router_api.return_value.get_resource.side_effect = OSError('disconnected')

    assert list(AddressListCollector.collect(router_entry)) == []
