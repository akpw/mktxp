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


from ipaddress import ip_address, ip_network

from routeros_api.query import IsEqualQuery, OrQuery

from mktxp.datasource.base_ds import BaseDSProcessor
from mktxp.datasource.system_resource_ds import SystemResourceMetricsDataSource
from mktxp.utils.utils import routerOS7_version


# Cost exported for an unreachable OSPF route.
# RouterOS 6 (/routing/ospf/route, seen on 6.49) reports the cost of an unreachable route as the string
# 'infinity' instead of a number; it has also reported the same route's cost as 4294967295 (0xFFFFFFFF).
# Both are exported as 4294967295, far above any real OSPF path cost (at most 0xFFFFFF), so one route
# keeps one value whichever form RouterOS uses. Costs are converted per route: an unreadable cost skips
# only that route instead of failing the whole read.
OSPF_UNREACHABLE_COST = 4294967295

# Destinations per /ip/route query when filling missing gateways (keeps each API sentence small)
GATEWAY_QUERY_CHUNK = 100


class OSPFRouteMetricsDataSource:
    '''OSPF route metrics data provider (RouterOS 6 and 7).

    RouterOS 7 reads /routing/route (ospf=yes); RouterOS 6 reads /routing/ospf/route.
    Both reads return OSPF routes only, so their size follows the OSPF domain, not the full routing table.
    '''

    @staticmethod
    def route_records(router_entry):
        '''OSPF routes as records with dst-address, gateway, interface, cost, area and instance keys,
        or None on error. A route whose cost cannot be read is skipped.'''
        try:
            api = router_entry.api_connection.router_api()
            if routerOS7_version(SystemResourceMetricsDataSource.os_version(router_entry)):
                routes = OSPFRouteMetricsDataSource._routeros7_routes(
                    api.get_resource('/routing/route').call('print', {}, {'ospf': 'yes'})
                )
            else:
                routes = OSPFRouteMetricsDataSource._routeros6_routes(
                    api.get_resource('/routing/ospf/route').call('print', {'detail': ''})
                )
        except Exception as exc:
            print(f'Error getting OSPF route info from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
            return None

        valid_routes = []
        for route in routes:
            cost = OSPFRouteMetricsDataSource.route_cost(route.get('cost'))
            if cost is None:
                print(f'Skipping OSPF route {route.get("dst-address", "")} with unknown cost {route.get("cost")!r} '
                      f'from router {router_entry.router_name}@{router_entry.config_entry.hostname}')
                continue
            route['cost'] = cost
            valid_routes.append(route)

        OSPFRouteMetricsDataSource.fill_missing_gateways(router_entry, valid_routes)
        return valid_routes

    @staticmethod
    def metric_records(router_entry, *, ospf_neighbors=None, metric_labels=None):
        '''Route metric records. `ospf_neighbors`: neighbor records already read in this scrape,
        used for the area / instance of RouterOS 7 routes.'''
        if metric_labels is None:
            metric_labels = []
        route_records = OSPFRouteMetricsDataSource.route_records(router_entry)
        if route_records is None:
            return None
        try:
            OSPFRouteMetricsDataSource._fill_area_instance(router_entry, route_records, ospf_neighbors or [])
            return BaseDSProcessor.trimmed_records(router_entry, router_records=route_records, metric_labels=metric_labels)
        except Exception as exc:
            print(f'Error processing OSPF route info from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
            return None

    @staticmethod
    def route_cost(value):
        '''Route cost as an int: 'infinity' (unreachable, RouterOS 6) -> OSPF_UNREACHABLE_COST, unreadable -> None.
        A numeric 4294967295 already equals OSPF_UNREACHABLE_COST.'''
        text = str(value if value is not None else '').strip().lower()
        if text == 'infinity':
            return OSPF_UNREACHABLE_COST
        try:
            return int(text)
        except ValueError:
            return None

    @staticmethod
    def fill_missing_gateways(router_entry, route_records):
        '''Fill the gateway and interface of OSPF routes that have none, in place.
        RouterOS 6 leaves both empty for imported external routes: the router installs them in /ip/route
        under their own protocol, with the real next hop. Take it from the active /ip/route entry for the
        same destination, preferring the main table.
        /ip/route is never read in full: only the entries for these destinations are requested, in one
        query per GATEWAY_QUERY_CHUNK destinations (?dst-address=... OR-ed together), and only when some
        route has no gateway. A route without an active /ip/route entry, or whose query fails, keeps the
        empty gateway.
        '''
        destinations = []
        for route in route_records:
            destination = route.get('dst-address', '')
            if not route.get('gateway') and destination and destination not in destinations:
                destinations.append(destination)
        if not destinations:
            return

        by_destination = {}
        for start in range(0, len(destinations), GATEWAY_QUERY_CHUNK):
            chunk = destinations[start:start + GATEWAY_QUERY_CHUNK]
            try:
                ip_routes = router_entry.api_connection.router_api().get_resource('/ip/route').call(
                    'print', {}, None, (_destination_query(chunk),)
                )
            except Exception as exc:
                print(f'Error getting /ip/route entries to fill OSPF gateways from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
                continue
            for ip_route in ip_routes:
                destination = ip_route.get('dst-address', '')
                if destination not in chunk or ip_route.get('active') != 'true' or not ip_route.get('gateway'):
                    continue
                # main table first: no routing-mark (6.x) / routing-table=main (7.x)
                in_main = not ip_route.get('routing-mark') and ip_route.get('routing-table', 'main') == 'main'
                best = by_destination.get(destination)
                if best is None or (in_main and not best[0]):
                    by_destination[destination] = (in_main, ip_route)
        by_destination = {destination: best[1] for destination, best in by_destination.items()}

        for route in route_records:
            ip_route = by_destination.get(route.get('dst-address', ''))
            if route.get('gateway') or not ip_route:
                continue
            route['gateway'] = ','.join(_strip_interface(gateway) for gateway in ip_route['gateway'].split(','))
            if not route.get('interface'):
                route['interface'] = _ip_route_interface(ip_route)

    @staticmethod
    def _routeros6_routes(raw_routes):
        return [{
            'dst-address': route.get('dst-address', ''),
            'gateway': route.get('gateway', '') or '',
            'interface': route.get('interface', '') or '',
            'cost': route.get('cost'),
            'instance': route.get('instance', '') or '',
            'area': route.get('area', '') or '',
        } for route in raw_routes]

    @staticmethod
    def _routeros7_routes(raw_routes):
        '''/routing/route can list several ECMP-flagged paths that resolve to the same
        destination / next hop / interface: keep one record per label set'''
        seen = set()
        routes = []
        for route in raw_routes:
            immediate_gw = route.get('immediate-gw', '') or ''
            interface = immediate_gw.split('%', 1)[1] if '%' in immediate_gw else ''
            gateway = _strip_interface(route.get('gateway', '') or immediate_gw)
            key = (route.get('dst-address', ''), gateway, interface)
            if key in seen:
                continue
            seen.add(key)
            routes.append({
                'dst-address': key[0],
                'gateway': gateway,
                'interface': interface,
                'cost': route.get('ospf.metric'),
                # RouterOS 7 route entries carry no area / instance; filled from neighbors / OSPF interfaces
                'instance': '',
                'area': '',
            })
        return routes

    @staticmethod
    def _fill_area_instance(router_entry, route_records, ospf_neighbors):
        '''RouterOS 7 route records carry no area / instance: take them from the neighbor whose address
        is the route gateway, then from the OSPF interface whose name or network matches the route.
        /routing/ospf/interface is read only when some route is still unresolved.'''
        def missing():
            return [route for route in route_records if not (route.get('area') and route.get('instance'))]

        if not missing():
            return

        by_neighbor_address = {
            neighbor['address']: {'area': neighbor.get('area', ''), 'instance': neighbor.get('instance', '')}
            for neighbor in ospf_neighbors if neighbor.get('address')
        }
        for route in missing():
            _apply_area_instance(route, by_neighbor_address.get(route.get('gateway', '')))

        unresolved = missing()
        if not unresolved:
            return
        try:
            ospf_interfaces = router_entry.api_connection.router_api().get_resource('/routing/ospf/interface').get()
        except Exception as exc:
            print(f'Error getting OSPF interfaces from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
            return

        by_name = {}
        by_network = []
        for ospf_interface in ospf_interfaces:
            meta = {'area': ospf_interface.get('area', ''), 'instance': ospf_interface.get('instance', '')}
            # the underlying interface can be under any of these keys
            for key in ('interface', 'name', 'link'):
                name = ospf_interface.get(key)
                if name and name not in by_name:
                    by_name[name] = meta
            network = ospf_interface.get('network') or ospf_interface.get('local-address') or ''
            if network:
                try:
                    by_network.append((ip_network(network.split('%', 1)[0], strict=False), meta))
                except ValueError:
                    pass
        for route in unresolved:
            meta = by_name.get(route.get('interface', ''))
            if not meta and route.get('gateway'):
                try:
                    gateway = ip_address(route['gateway'])
                    meta = next((candidate for network, candidate in by_network if gateway in network), None)
                except ValueError:
                    pass
            _apply_area_instance(route, meta)


def _destination_query(destinations):
    '''RouterOS API query for /ip/route entries with any of these destinations'''
    queries = [IsEqualQuery('dst-address', destination) for destination in destinations]
    return queries[0] if len(queries) == 1 else OrQuery(*queries)


def _strip_interface(gateway):
    '''192.0.2.1%ether1 -> 192.0.2.1'''
    return (gateway or '').split('%', 1)[0]


def _ip_route_interface(ip_route):
    '''Outgoing interface(s) of an /ip/route entry.
    7.x: immediate-gw "192.0.2.1%ether1"; 6.x: gateway-status "192.0.2.1 reachable via  ether1",
    comma-separated for equal-cost paths.'''
    immediate_gw = ip_route.get('immediate-gw', '') or ''
    if '%' in immediate_gw:
        return immediate_gw.split('%', 1)[1]
    status = ip_route.get('gateway-status', '') or ''
    return ','.join(part.split('via', 1)[1].strip() for part in status.split(',') if 'via' in part)


def _apply_area_instance(route, meta):
    if not meta:
        return
    if not route.get('area'):
        route['area'] = meta.get('area', '')
    if not route.get('instance'):
        route['instance'] = meta.get('instance', '')
