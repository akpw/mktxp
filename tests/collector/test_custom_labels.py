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
from mktxp.collector.address_list_collector import AddressListCollector
from mktxp.collector.capsman_collector import CapsmanCollector
from mktxp.collector.connection_collector import IPConnectionCollector
from mktxp.collector.dhcp_collector import DHCPCollector
from mktxp.collector.dns_collector import DNSCollector
from mktxp.collector.firewall_collector import FirewallCollector
from mktxp.collector.pool_collector import PoolCollector
from mktxp.collector.route_collector import RouteCollector
from mktxp.flow.router_entry import RouterEntryWirelessType

RESPONSES = {
    '/ip/firewall/filter': [{'chain': 'input', 'action': 'accept', 'bytes': '10', 'log': 'false'}],
    '/ip/firewall/connection/': [{'src-address': '10.0.0.5:1234', 'dst-address': '1.1.1.1:53', 'protocol': 'udp'}],
    '/ip/pool': [{'name': 'lan', 'ranges': '10.0.0.10-10.0.0.19'}],
    '/ip/pool/used': [{'pool': 'lan'}],
    '/ip/dns': [{'cache-size': '2048', 'cache-used': '100'}],
    '/ip/dhcp-server/lease': [{'server': 'lan', 'address': '10.0.0.5', 'mac-address': 'AA:BB:CC:DD:EE:FF'}],
    '/interface/wifi/registration-table': [{'interface': 'wifi1', 'mac-address': 'AA:BB:CC:DD:EE:FF'}],
}


class Records(list):
    done_message = {'ret': '1'}


def _router_entry(custom_labels):
    def get_resource(path):
        resource = MagicMock()
        resource.get.return_value = Records(RESPONSES.get(path, []))
        resource.call.return_value = Records(RESPONSES.get(path, []))
        return resource

    router_entry = MagicMock()
    router_entry.router_id = {'routerboard_name': 'router', 'routerboard_address': '10.0.0.1'}
    router_entry.config_entry.custom_labels = custom_labels
    router_entry.config_entry.address_list = 'blocked'
    router_entry.config_entry.address_list_entries = True
    router_entry.dhcp_records = None
    router_entry.dhcp_entry = router_entry
    router_entry.capsman_entry = router_entry
    router_entry.wireless_type = RouterEntryWirelessType.WIFI
    router_entry.api_connection.router_api.return_value.get_resource.side_effect = get_resource
    return router_entry


COLLECTORS = [
    (AddressListCollector, 'mktxp_firewall_address_list_selected_count'),
    (CapsmanCollector, 'mktxp_capsman_registrations_count'),
    (IPConnectionCollector, 'mktxp_connection_stats'),
    (DHCPCollector, 'mktxp_dhcp_lease_active_count'),
    (DNSCollector, 'mktxp_dns_info'),
    (FirewallCollector, 'mktxp_firewall_filter'),
    (PoolCollector, 'mktxp_ip_pool_used'),
    (RouteCollector, 'mktxp_routes_total_routes'),
]


@pytest.mark.parametrize("collector, metric_name", COLLECTORS)
def test_custom_labels_on_every_metric(collector, metric_name):
    metrics = {metric.name: metric.samples for metric in collector.collect(_router_entry('dc:london, rack=a1'))}

    assert metrics[metric_name]
    for name, samples in metrics.items():
        for sample in samples:
            assert (sample.labels.get('dc'), sample.labels.get('rack')) == ('london', 'a1'), name


@pytest.mark.parametrize("collector, metric_name", COLLECTORS)
def test_no_extra_labels_without_custom_labels(collector, metric_name):
    metrics = {metric.name: metric.samples for metric in collector.collect(_router_entry(None))}

    assert metrics[metric_name]
    for samples in metrics.values():
        for sample in samples:
            assert not {'dc', 'rack', '__custom__labels__metadata_id__'} & set(sample.labels)
