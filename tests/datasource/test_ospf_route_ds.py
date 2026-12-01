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

from mktxp.datasource.ospf_route_ds import OSPFRouteMetricsDataSource, OSPF_UNREACHABLE_COST, GATEWAY_QUERY_CHUNK


ROUTER_ID = {
    'routerboard_name': 'router-a',
    'routerboard_address': '192.0.2.1',
}
ROS7 = '7.15 (stable)'
ROS6 = '6.49.23 (stable)'


def _router_entry(resources):
    router_entry = Mock()
    router_entry.router_name = 'router-a'
    router_entry.config_entry.hostname = '192.0.2.1'
    router_entry.router_id = ROUTER_ID
    router_entry.config_entry.custom_labels = False
    router_entry.api_connection.router_api.return_value.get_resource.side_effect = lambda path: resources[path]
    return router_entry


def _resource(records):
    resource = Mock()
    resource.call.return_value = records
    resource.get.return_value = records
    return resource


def _queried_destinations(additional_queries):
    '''Destinations of a ?dst-address=... (OR-ed) query, as the RouterOS API words show them'''
    words = [word for query in additional_queries for word in query.get_api_format()]
    return [word.decode().split('=', 1)[1] for word in words if word.startswith(b'?dst-address=')]


def _ip_route_resource(by_destination):
    '''/ip/route that answers destination queries only, with the entries of every queried destination'''
    resource = Mock()
    resource.call.side_effect = lambda command, arguments, queries, additional_queries: [
        entry for destination in _queried_destinations(additional_queries) for entry in by_destination.get(destination, [])
    ]
    resource.get.side_effect = AssertionError('/ip/route must not be read in full')
    return resource


def _route_records(router_entry, version):
    with patch('mktxp.datasource.ospf_route_ds.SystemResourceMetricsDataSource.os_version', return_value=version):
        return OSPFRouteMetricsDataSource.route_records(router_entry)


def test_routeros7_routes_are_normalized_and_ecmp_duplicates_removed():
    routes = _resource([
        {'dst-address': '198.51.100.0/24', 'gateway': '192.0.2.2%ether1', 'immediate-gw': '192.0.2.2%ether1', 'ospf.metric': '20'},
        {'dst-address': '198.51.100.0/24', 'gateway': '192.0.2.2', 'immediate-gw': '192.0.2.2%ether1', 'ospf.metric': '20'},
        {'dst-address': '203.0.113.0/24', 'gateway': '192.0.2.3', 'immediate-gw': '192.0.2.3%ether2', 'ospf.metric': '30'},
    ])
    router_entry = _router_entry({'/routing/route': routes})

    result = _route_records(router_entry, ROS7)

    routes.call.assert_called_once_with('print', {}, {'ospf': 'yes'})
    assert result == [
        {'dst-address': '198.51.100.0/24', 'gateway': '192.0.2.2', 'interface': 'ether1', 'cost': 20, 'instance': '', 'area': ''},
        {'dst-address': '203.0.113.0/24', 'gateway': '192.0.2.3', 'interface': 'ether2', 'cost': 30, 'instance': '', 'area': ''},
    ]


def test_routeros6_routes_come_from_routing_ospf_route():
    routes = _resource([
        {'.id': '*1', 'instance': 'default', 'dst-address': '198.51.100.0/24', 'state': 'intra-area', 'cost': '10',
         'gateway': '192.0.2.2', 'interface': 'gre-tunnel1', 'area': 'backbone'},
    ])
    router_entry = _router_entry({'/routing/ospf/route': routes})

    result = _route_records(router_entry, ROS6)

    routes.call.assert_called_once_with('print', {'detail': ''})
    assert result == [
        {'dst-address': '198.51.100.0/24', 'gateway': '192.0.2.2', 'interface': 'gre-tunnel1', 'cost': 10, 'instance': 'default', 'area': 'backbone'},
    ]


def test_unreachable_route_cost_and_unreadable_cost_do_not_drop_other_routes():
    routes = _resource([
        {'dst-address': '198.51.100.0/24', 'gateway': '192.0.2.2', 'interface': 'ether1', 'area': 'backbone', 'instance': 'default', 'cost': '10'},
        {'dst-address': '198.51.100.7/32', 'gateway': '192.0.2.2', 'interface': 'ether1', 'area': 'external', 'instance': 'default', 'cost': 'infinity'},
        {'dst-address': '198.51.100.8/32', 'gateway': '192.0.2.2', 'interface': 'ether1', 'area': 'external', 'instance': 'default', 'cost': '4294967295'},
        {'dst-address': '198.51.100.9/32', 'gateway': '192.0.2.2', 'interface': 'ether1', 'area': 'external', 'instance': 'default', 'cost': 'n/a'},
    ])
    router_entry = _router_entry({'/routing/ospf/route': routes})

    result = _route_records(router_entry, ROS6)

    assert [(r['dst-address'], r['cost']) for r in result] == [
        ('198.51.100.0/24', 10),
        ('198.51.100.7/32', OSPF_UNREACHABLE_COST),
        ('198.51.100.8/32', OSPF_UNREACHABLE_COST),
    ]


def test_route_cost_parsing():
    assert OSPF_UNREACHABLE_COST == 4294967295
    assert OSPFRouteMetricsDataSource.route_cost('20') == 20
    assert OSPFRouteMetricsDataSource.route_cost(' Infinity ') == OSPF_UNREACHABLE_COST
    assert OSPFRouteMetricsDataSource.route_cost('') is None
    assert OSPFRouteMetricsDataSource.route_cost(None) is None
    assert OSPFRouteMetricsDataSource.route_cost('10/20') is None


def test_routes_return_none_on_api_error():
    router_entry = _router_entry({})
    router_entry.api_connection.router_api.return_value.get_resource.side_effect = Exception('boom')

    assert _route_records(router_entry, ROS7) is None


def test_routeros6_missing_gateway_filled_from_active_ip_route_queried_per_destination():
    # an imported external route has an empty gateway / interface in /routing/ospf/route;
    # the real next hop is in /ip/route
    ospf_routes = _resource([
        {'dst-address': '198.51.100.0/24', 'gateway': '192.0.2.2', 'interface': 'gre-tunnel1', 'area': 'backbone', 'instance': 'default', 'cost': '10'},
        {'dst-address': '203.0.113.0/25', 'gateway': '', 'interface': '', 'area': 'external', 'instance': 'default', 'cost': '20'},
        {'dst-address': '203.0.113.128/25', 'gateway': '', 'interface': '', 'area': 'external', 'instance': 'default', 'cost': '20'},
    ])
    ip_routes = _ip_route_resource({
        '203.0.113.0/25': [
            {'dst-address': '203.0.113.0/25', 'gateway': '192.0.2.9', 'gateway-status': '192.0.2.9 reachable via  ether2',
             'routing-mark': 'other', 'active': 'true', 'static': 'true'},
            {'dst-address': '203.0.113.0/25', 'gateway': '192.0.2.5', 'gateway-status': '192.0.2.5 reachable via  ether1',
             'active': 'true', 'static': 'true'},
            {'dst-address': '203.0.113.0/25', 'gateway': '192.0.2.2', 'gateway-status': '192.0.2.2 reachable via  gre-tunnel1',
             'ospf': 'true'},
        ],
        # no active entry: the gateway stays empty
        '203.0.113.128/25': [
            {'dst-address': '203.0.113.128/25', 'gateway': '192.0.2.7', 'gateway-status': '192.0.2.7 unreachable'},
        ],
    })
    router_entry = _router_entry({'/routing/ospf/route': ospf_routes, '/ip/route': ip_routes})

    result = _route_records(router_entry, ROS6)

    # one request for both destinations: ?dst-address=... ?dst-address=... ?#|
    assert ip_routes.call.call_count == 1
    words = ip_routes.call.call_args.args[3][0].get_api_format()
    assert words == [b'?dst-address=203.0.113.0/25', b'?dst-address=203.0.113.128/25', b'?#|']
    assert [(r['dst-address'], r['gateway'], r['interface']) for r in result] == [
        ('198.51.100.0/24', '192.0.2.2', 'gre-tunnel1'),
        ('203.0.113.0/25', '192.0.2.5', 'ether1'),
        ('203.0.113.128/25', '', ''),
    ]


def test_routeros6_fill_keeps_equal_cost_gateways():
    ospf_routes = _resource([{'dst-address': '203.0.113.0/24', 'gateway': '', 'interface': '', 'cost': '20'}])
    ip_routes = _ip_route_resource({'203.0.113.0/24': [{
        'dst-address': '203.0.113.0/24', 'gateway': '192.0.2.2,192.0.2.3', 'active': 'true',
        'gateway-status': '192.0.2.2 reachable via  gre-tunnel1,192.0.2.3 reachable via  gre-tunnel2',
    }]})
    router_entry = _router_entry({'/routing/ospf/route': ospf_routes, '/ip/route': ip_routes})

    result = _route_records(router_entry, ROS6)

    assert (result[0]['gateway'], result[0]['interface']) == ('192.0.2.2,192.0.2.3', 'gre-tunnel1,gre-tunnel2')


def test_no_ip_route_query_when_all_gateways_are_present():
    ospf_routes = _resource([{'dst-address': '198.51.100.0/24', 'gateway': '192.0.2.2', 'interface': 'ether1', 'cost': '10'}])
    router_entry = _router_entry({'/routing/ospf/route': ospf_routes})  # no /ip/route: a query would raise KeyError

    result = _route_records(router_entry, ROS6)

    assert result[0]['gateway'] == '192.0.2.2'


def test_failed_gateway_query_keeps_the_route():
    ospf_routes = _resource([{'dst-address': '203.0.113.0/24', 'gateway': '', 'interface': '', 'cost': '20'}])
    ip_routes = Mock()
    ip_routes.call.side_effect = Exception('timeout')
    router_entry = _router_entry({'/routing/ospf/route': ospf_routes, '/ip/route': ip_routes})

    result = _route_records(router_entry, ROS6)

    assert [(r['dst-address'], r['gateway'], r['cost']) for r in result] == [('203.0.113.0/24', '', 20)]


def test_gateway_queries_are_chunked():
    destinations = [f'203.0.113.{n}/32' for n in range(GATEWAY_QUERY_CHUNK + 1)]
    ospf_routes = _resource([{'dst-address': d, 'gateway': '', 'interface': '', 'cost': '20'} for d in destinations])
    ip_routes = _ip_route_resource({
        destinations[-1]: [{'dst-address': destinations[-1], 'gateway': '192.0.2.5', 'immediate-gw': '192.0.2.5%ether1', 'active': 'true'}],
    })
    router_entry = _router_entry({'/routing/ospf/route': ospf_routes, '/ip/route': ip_routes})

    result = _route_records(router_entry, ROS6)

    assert [len(_queried_destinations(c.args[3])) for c in ip_routes.call.call_args_list] == [GATEWAY_QUERY_CHUNK, 1]
    assert (result[-1]['gateway'], result[-1]['interface']) == ('192.0.2.5', 'ether1')
    assert result[0]['gateway'] == ''


def test_failed_ip_route_resource_keeps_the_routes():
    ospf_routes = _resource([
        {'dst-address': '198.51.100.0/24', 'gateway': '192.0.2.2', 'interface': 'ether1', 'cost': '10'},
        {'dst-address': '203.0.113.0/24', 'gateway': '', 'interface': '', 'cost': '20'},
    ])
    router_entry = _router_entry({'/routing/ospf/route': ospf_routes})  # no /ip/route: get_resource raises KeyError

    result = _route_records(router_entry, ROS6)

    assert [(r['dst-address'], r['gateway']) for r in result] == [('198.51.100.0/24', '192.0.2.2'), ('203.0.113.0/24', '')]


def test_routeros7_fill_uses_immediate_gw_interface():
    routes = _resource([{'dst-address': '203.0.113.0/24', 'gateway': '', 'immediate-gw': '', 'ospf.metric': '20'}])
    ip_routes = _ip_route_resource({'203.0.113.0/24': [{
        'dst-address': '203.0.113.0/24', 'gateway': '192.0.2.5', 'immediate-gw': '192.0.2.5%ether1',
        'routing-table': 'main', 'active': 'true',
    }]})
    router_entry = _router_entry({'/routing/route': routes, '/ip/route': ip_routes})

    result = _route_records(router_entry, ROS7)

    assert (result[0]['gateway'], result[0]['interface']) == ('192.0.2.5', 'ether1')


def test_routeros7_area_from_neighbors_skips_ospf_interface_read():
    routes = _resource([{'dst-address': '198.51.100.0/24', 'gateway': '192.0.2.2', 'immediate-gw': '192.0.2.2%ether1', 'ospf.metric': '20'}])
    router_entry = _router_entry({'/routing/route': routes})  # no /routing/ospf/interface: a read would raise KeyError
    neighbors = [{'address': '192.0.2.2', 'area': 'backbone', 'instance': 'ospf-instance-1'}]

    with patch('mktxp.datasource.ospf_route_ds.SystemResourceMetricsDataSource.os_version', return_value=ROS7):
        result = OSPFRouteMetricsDataSource.metric_records(
            router_entry, ospf_neighbors=neighbors,
            metric_labels=['instance', 'dst_address', 'gateway', 'interface', 'area', 'cost'],
        )

    assert result == [{
        **ROUTER_ID,
        'instance': 'ospf-instance-1', 'dst_address': '198.51.100.0/24', 'gateway': '192.0.2.2',
        'interface': 'ether1', 'area': 'backbone', 'cost': 20,
    }]


def test_routeros7_area_falls_back_to_ospf_interface_name_or_network():
    routes = _resource([
        {'dst-address': '198.51.100.0/24', 'gateway': '192.0.2.9', 'immediate-gw': '192.0.2.9%vlan9', 'ospf.metric': '20'},
        {'dst-address': '203.0.113.0/24', 'gateway': '192.0.2.130', 'immediate-gw': '192.0.2.130%vlan10', 'ospf.metric': '30'},
    ])
    interfaces = _resource([
        {'interface': 'vlan9', 'area': 'area1', 'instance': 'ospf-instance-1'},
        {'name': 'lo-ospf', 'network': '192.0.2.128/25', 'area': 'area2', 'instance': 'ospf-instance-1'},
    ])
    router_entry = _router_entry({'/routing/route': routes, '/routing/ospf/interface': interfaces})

    with patch('mktxp.datasource.ospf_route_ds.SystemResourceMetricsDataSource.os_version', return_value=ROS7):
        result = OSPFRouteMetricsDataSource.metric_records(router_entry, ospf_neighbors=[], metric_labels=['dst_address', 'area', 'instance'])

    assert [(r['dst_address'], r['area'], r['instance']) for r in result] == [
        ('198.51.100.0/24', 'area1', 'ospf-instance-1'),
        ('203.0.113.0/24', 'area2', 'ospf-instance-1'),
    ]
