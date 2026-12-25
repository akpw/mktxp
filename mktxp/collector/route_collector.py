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


from mktxp.collector.base_collector import BaseCollector
from mktxp.datasource.base_ds import BaseDSProcessor
from mktxp.datasource.route_ds import RouteMetricsDataSource


class RouteCollector(BaseCollector):
    ''' IP Route Metrics collector
    '''
    @staticmethod
    def collect(router_entry):
        route_labels = ['connect', 'dynamic', 'static', 'bgp', 'ospf']

        if router_entry.config_entry.route:
            route_counts = RouteMetricsDataSource.metric_records(router_entry, metric_labels=route_labels)
            if route_counts:
                yield from RouteCollector._emit_route_metrics(router_entry, route_counts, ipv6=False)

        if router_entry.config_entry.ipv6_route:
            route_counts = RouteMetricsDataSource.metric_records(router_entry, metric_labels=route_labels, ipv6=True)
            if route_counts:
                yield from RouteCollector._emit_route_metrics(router_entry, route_counts, ipv6=True)

    @staticmethod
    def _emit_route_metrics(router_entry, route_counts, ipv6=False):
        name_suffix = '_ipv6' if ipv6 else ''
        doc_suffix = ' (IPv6)' if ipv6 else ''

        total_routes_records = BaseDSProcessor.label_records(
            router_entry, [{'count': route_counts['total_routes']}]
        )
        yield BaseCollector.gauge_collector(
            f'routes_total_routes{name_suffix}',
            f'Overall number of routes in RIB{doc_suffix}',
            total_routes_records,
            'count',
        )

        if 'active_routes' in route_counts:
            active_routes_records = BaseDSProcessor.label_records(
                router_entry, [{'count': route_counts['active_routes']}]
            )
            yield BaseCollector.gauge_collector(
                f'routes_active_routes{name_suffix}',
                f'Overall number of active routes in RIB{doc_suffix}',
                active_routes_records,
                'count',
            )

        route_per_protocol_records = BaseDSProcessor.label_records(
            router_entry,
            [{'protocol': key, 'count': value} for key, value in route_counts['routes_per_protocol'].items()],
        )
        yield BaseCollector.gauge_collector(
            f'routes_protocol_count{name_suffix}',
            f'Number of routes per protocol in RIB{doc_suffix}',
            route_per_protocol_records,
            'count',
            ['protocol'],
        )

        if 'active_routes_per_protocol' in route_counts:
            active_per_protocol_records = BaseDSProcessor.label_records(
                router_entry,
                [{'protocol': key, 'count': value} for key, value in route_counts['active_routes_per_protocol'].items()],
            )
            yield BaseCollector.gauge_collector(
                f'routes_active_protocol_count{name_suffix}',
                f'Number of active routes per protocol in RIB{doc_suffix}',
                active_per_protocol_records,
                'count',
                ['protocol'],
            )
