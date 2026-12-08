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

from mktxp.collector.ethernet_stats_collector import EthernetStatsCollector


# Trimmed `/interface/ethernet print stats` replies. Each Ethernet chip reports
# its own set of counters: a CCR1036 port has rx-code-error and checksum
# counters, a CCR2216 port has per-queue counters and no rx-code-error.
CCR1036_ETHER1 = {
    'name': 'ether1', 'default-name': 'ether1', 'mtu': '1500', 'arp-accept': 'true',
    'driver-rx-byte': '900', 'driver-rx-packet': '9', 'rx-bytes': '1000', 'rx-packet': '10',
    'tx-bytes': '2000', 'tx-packet': '20',
    'rx-fcs-error': '5', 'rx-code-error': '2', 'rx-align-error': '0', 'rx-jabber': '0',
    'rx-tcp-checksum-error': '1', 'tx-fcs-error': '0', 'tx-late-collision': '0',
    'rx-broadcast': '3', 'rx-multicast': '4', 'rx-pause': '0', 'tx-pause': '0',
    'rx-64': '7', 'rx-65-127': '8', 'rx-1519-max': '0', 'tx-64': '6',
}
CCR2216_SFP = {
    'name': 'sfp28-3', 'default-name': 'sfp28-3',
    'rx-fcs-error': '11', 'rx-drop': '3', 'rx-error-events': '1', 'rx-unicast': '50',
    'tx-drop-packet': '4', 'tx-drop-byte': '400',
    'tx-rx-64': '12', 'tx-rx-1024-max': '13',
    'tx-queue0-packet': '100', 'tx-queue0-byte': '6400', 'tx-queue7-packet': '1',
    'tx-drop-queue3-packet': '2', 'tx-drop-queue3-byte': '128',
}


def _router_entry(records, *, enabled=True, interface_name_format='name'):
    router_entry = Mock()
    router_entry.router_id = {'routerboard_name': 'test-router', 'routerboard_address': '192.168.88.1'}
    router_entry.config_entry.ethernet_stats = enabled
    router_entry.config_entry.custom_labels = None
    router_entry.config_entry.interface_name_format = interface_name_format
    router_entry.api_connection.router_api.return_value.get_resource.return_value.call.return_value = records
    return router_entry


def _samples(metrics, name):
    return {
        tuple(sorted((key, value) for key, value in sample.labels.items()
                     if key not in ('routerboard_name', 'routerboard_address'))): float(sample.value)
        for sample in metrics[name].samples
    }


def _collect(records, **kwargs):
    return {metric.name: metric for metric in EthernetStatsCollector.collect(_router_entry(records, **kwargs))}


def test_disabled_collector_does_not_query_the_router():
    router_entry = _router_entry([CCR1036_ETHER1], enabled=False)

    assert list(EthernetStatsCollector.collect(router_entry)) == []
    router_entry.api_connection.router_api.assert_not_called()


def test_error_and_traffic_counters_are_exported_per_interface():
    metrics = _collect([CCR1036_ETHER1, CCR2216_SFP])

    assert _samples(metrics, 'mktxp_ethernet_rx_fcs_error') == {
        (('name', 'ether1'),): 5.0, (('name', 'sfp28-3'),): 11.0,
    }
    assert _samples(metrics, 'mktxp_ethernet_rx_tcp_checksum_error') == {(('name', 'ether1'),): 1.0}
    assert _samples(metrics, 'mktxp_ethernet_rx_unicast') == {(('name', 'sfp28-3'),): 50.0}
    assert _samples(metrics, 'mktxp_ethernet_tx_drop_packet') == {(('name', 'sfp28-3'),): 4.0}
    assert all(sample.name.endswith('_total') for sample in metrics['mktxp_ethernet_rx_fcs_error'].samples)


def test_counters_missing_on_a_chip_are_not_fabricated_as_zero():
    metrics = _collect([CCR1036_ETHER1, CCR2216_SFP])

    # the CCR2216 port has no rx-code-error, the CCR1036 port has no rx-drop
    assert _samples(metrics, 'mktxp_ethernet_rx_code_error') == {(('name', 'ether1'),): 2.0}
    assert _samples(metrics, 'mktxp_ethernet_rx_drop') == {(('name', 'sfp28-3'),): 3.0}


def test_counters_no_interface_reports_are_not_exported():
    metrics = _collect([CCR1036_ETHER1])

    assert 'mktxp_ethernet_rx_drop' not in metrics
    assert 'mktxp_ethernet_tx_queue_packet' not in metrics


def test_byte_packet_and_settings_fields_are_left_to_other_collectors():
    metrics = _collect([CCR1036_ETHER1])

    for name in ('rx_bytes', 'tx_bytes', 'rx_packet', 'tx_packet', 'driver_rx_byte',
                 'driver_rx_packet', 'mtu', 'arp_accept', 'default_name'):
        assert f'mktxp_ethernet_{name}' not in metrics


def test_frame_size_histogram_uses_direction_and_size_labels():
    metrics = _collect([CCR1036_ETHER1, CCR2216_SFP])

    assert _samples(metrics, 'mktxp_ethernet_frames_by_size') == {
        (('direction', 'rx'), ('name', 'ether1'), ('size', '64')): 7.0,
        (('direction', 'rx'), ('name', 'ether1'), ('size', '65-127')): 8.0,
        (('direction', 'rx'), ('name', 'ether1'), ('size', '1519-max')): 0.0,
        (('direction', 'tx'), ('name', 'ether1'), ('size', '64')): 6.0,
        (('direction', 'tx_rx'), ('name', 'sfp28-3'), ('size', '64')): 12.0,
        (('direction', 'tx_rx'), ('name', 'sfp28-3'), ('size', '1024-max')): 13.0,
    }


def test_tx_queue_counters_use_a_queue_label():
    metrics = _collect([CCR2216_SFP])

    assert _samples(metrics, 'mktxp_ethernet_tx_queue_packet') == {
        (('name', 'sfp28-3'), ('queue', '0')): 100.0,
        (('name', 'sfp28-3'), ('queue', '7')): 1.0,
    }
    assert _samples(metrics, 'mktxp_ethernet_tx_queue_byte') == {(('name', 'sfp28-3'), ('queue', '0')): 6400.0}
    assert _samples(metrics, 'mktxp_ethernet_tx_queue_drop_packet') == {(('name', 'sfp28-3'), ('queue', '3')): 2.0}
    assert _samples(metrics, 'mktxp_ethernet_tx_queue_drop_byte') == {(('name', 'sfp28-3'), ('queue', '3')): 128.0}


def test_interface_name_follows_interface_name_format():
    record = dict(CCR1036_ETHER1, comment='Uplink')
    metrics = _collect([record], interface_name_format='combined')

    assert _samples(metrics, 'mktxp_ethernet_rx_fcs_error') == {(('name', 'ether1 (Uplink)'),): 5.0}
    assert ('direction', 'rx') in next(iter(_samples(metrics, 'mktxp_ethernet_frames_by_size')))
    assert all(dict(labels)['name'] == 'ether1 (Uplink)' for labels in _samples(metrics, 'mktxp_ethernet_frames_by_size'))


def test_router_error_yields_no_metrics():
    router_entry = _router_entry([])
    router_entry.api_connection.router_api.return_value.get_resource.return_value.call.side_effect = Exception('timeout')

    assert list(EthernetStatsCollector.collect(router_entry)) == []
