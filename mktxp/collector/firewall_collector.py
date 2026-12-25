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
from mktxp.datasource.firewall_ds import FirewallMetricsDataSource


_FIREWALL_TABLES = (
    ('filter', 'firewall_filter', 'Total amount of bytes matched by firewall rules'),
    ('raw', 'firewall_raw', 'Total amount of bytes matched by raw firewall rules'),
    ('nat', 'firewall_nat', 'Total amount of bytes matched by NAT rules'),
    ('mangle', 'firewall_mangle', 'Total amount of bytes matched by Mangle rules'),
)


class FirewallCollector(BaseCollector):
    ''' Firewall rules traffic metrics collector
    '''
    @staticmethod
    def collect(router_entry):
        firewall_labels = ['chain', 'action', 'bytes', 'comment', 'log', 'out_interface', 'protocol']

        if router_entry.config_entry.firewall:
            yield from FirewallCollector._collect_tables(router_entry, firewall_labels, ipv6=False)

        if router_entry.config_entry.ipv6_firewall:
            yield from FirewallCollector._collect_tables(router_entry, firewall_labels, ipv6=True)

    @staticmethod
    def _collect_tables(router_entry, firewall_labels, ipv6=False):
        name_suffix = '_ipv6' if ipv6 else ''
        doc_suffix = ' (IPv6)' if ipv6 else ''

        for filter_path, metric_name, doc in _FIREWALL_TABLES:
            raw_records = FirewallMetricsDataSource.metric_records(
                router_entry, metric_labels=firewall_labels, filter_path=filter_path, ipv6=ipv6
            )
            if raw_records:
                metrics_records = BaseDSProcessor.label_records(
                    router_entry,
                    [FirewallCollector._format_rule_record(record) for record in raw_records],
                )
                yield BaseCollector.counter_collector(
                    f'{metric_name}{name_suffix}',
                    f'{doc}{doc_suffix}',
                    metrics_records,
                    'bytes',
                    ['name', 'log'],
                )

    @staticmethod
    def _format_rule_record(firewall_record):
        name = f"| {firewall_record.get('chain', ' ')} | {firewall_record.get('action', ' ')} | {firewall_record.get('comment', ' ')}"
        out_interface = firewall_record.get('out_interface')
        protocol = firewall_record.get('protocol')
        if out_interface:
            name = f"{name} | {out_interface}"
        if protocol:
            name = f"{name} | {protocol}"
        return {
            'name': name,
            'log': firewall_record['log'],
            'bytes': firewall_record.get('bytes', 0),
        }
