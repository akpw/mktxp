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


from mktxp.datasource.base_ds import BaseDSProcessor
from mktxp.datasource.system_resource_ds import SystemResourceMetricsDataSource
from mktxp.utils.utils import routerOS7_version
from mktxp.flow.processor.enrichment import format_interface_name

class BaseInterfaceDataSource:
    @staticmethod
    def rewrite_interface_names(router_entry, metric_records):
        for metric_record in metric_records:
            if not metric_record.get('default-name'):
                metric_record['default-name'] = metric_record.get('name', '')

            if metric_record.get('comment'):
                metric_record['name'] = format_interface_name(
                    metric_record['name'],
                    metric_record['comment'],
                    router_entry.config_entry.interface_name_format
                )

        return metric_records


class InterfaceMetricsDataSource(BaseInterfaceDataSource):
    """ Interface Monitor Metrics data provider
    """
    @staticmethod
    def metric_records(router_entry, *, metric_labels=None, kind='ethernet', additional_proplist=None,
                       translation_table=None):
        if metric_labels is None:
            metric_labels = []

        if additional_proplist is None:
            additional_proplist = []

        call_params = {
            '.proplist': ','.join(['name', 'running', 'disabled'] + additional_proplist)
        }

        try:
            interface_records = router_entry.api_connection.router_api().get_resource(
                f'/interface/{kind}'
            ).call(
                'print',
                call_params
            )
            interface_records = BaseInterfaceDataSource.rewrite_interface_names(router_entry, interface_records)
            return BaseDSProcessor.trimmed_records(
                router_entry,
                router_records=interface_records,
                metric_labels=metric_labels,
                translation_table=translation_table
            )
        except Exception as exc:
            print(f'Error getting {kind} interface info from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
            return None


class InterfaceTrafficMetricsDataSource(BaseInterfaceDataSource):
    """ Interface Traffic Metrics data provider
    """
    @staticmethod
    def metric_records(router_entry, *, metric_labels, translation_table=None):
        metric_labels = metric_labels or []
        try:
            # get stats for all existing interfaces
            metric_stats_records = router_entry.api_connection.router_api().get_resource(
                '/interface'
            ).call(
                'print',
                {'stats': 'detail'}
            )
            metric_stats_records = BaseInterfaceDataSource.rewrite_interface_names(router_entry, metric_stats_records)
            return BaseDSProcessor.trimmed_records(
                router_entry=router_entry,
                router_records=metric_stats_records,
                metric_labels=metric_labels,
                translation_table=translation_table,
            )
        except Exception as exc:
            print(f'Error getting interface traffic stats info from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
            return None


class InterfaceMonitorMetricsDataSource:
    """ Interface Monitor Metrics data provider
    """
    @staticmethod
    def metric_records(router_entry, *, metric_labels = None, translation_table = None, kind = 'ethernet', running_only = True):
        if metric_labels is None:
            metric_labels = []

        ver = SystemResourceMetricsDataSource.os_version(router_entry)
        # On RouterOS 7, the 'monitor' action was replaced with 'info' for LTE interfaces, and the 'number' key was replaced with 'numbers'
        monitor_action = 'info' if kind == 'lte' and not routerOS7_version(ver) else 'monitor'
        monitor_numbers_key = 'number' if kind == 'lte' and not routerOS7_version(ver) else 'numbers'

        try:
            resource = router_entry.api_connection.router_api().get_resource(f'/interface/{kind}')
            interfaces = resource.call('print', {'.proplist':'.id,name,comment,running'})

            interface_monitor_records = []
            for interface in interfaces:
                if not running_only or interface['running'] == 'true':
                    target_id = interface.get('id') or interface.get('.id')
                    if not target_id:
                        print(f'Skipping {kind} interface {interface.get("name", "<unknown>")} without .id on router {router_entry.router_name}@{router_entry.config_entry.hostname}')
                        continue
                    try:
                        monitor_reply = resource.call(monitor_action, {'once':'', monitor_numbers_key: target_id})
                    except Exception as exc:
                        print(f'Error getting {kind} interface monitor info for {interface.get("name", target_id)} from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
                        continue
                    if not monitor_reply:
                        continue
                    interface_monitor_record = monitor_reply[0]
                else:
                    # unless explicitly requested, no need to do a monitor call for not running interfaces
                    interface_monitor_record = {'name': interface['name'], 'status': 'no-link'}

                # Apply interface name formatting based on config
                if interface.get('comment'):
                    # Format name with comment using centralized function
                    interface_monitor_record['name'] = format_interface_name(
                        interface['name'],
                        interface['comment'],
                        router_entry.config_entry.interface_name_format
                    )
                interface_monitor_record.setdefault('name', interface['name'])
                interface_monitor_records.append(interface_monitor_record)

            # With wifiwave2, Mikrotik renamed the field 'registered-clients' to 'registered-peers'
            # For backward compatibility, including both variants
            for interface_monitor_record in interface_monitor_records:
                if 'registered-peers' in interface_monitor_record:
                    interface_monitor_record['registered-clients'] = interface_monitor_record['registered-peers']
            return BaseDSProcessor.trimmed_records(router_entry, router_records = interface_monitor_records, metric_labels = metric_labels, translation_table=translation_table)
        except Exception as exc:
            print(f'Error getting {kind} interface monitor info from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
            return None

class BridgeVlanMetricsDataSource(BaseInterfaceDataSource):
    @staticmethod
    def metric_records(router_entry, *, metric_labels=None, additional_proplist=None, translation_table=None):
        # Ensure metric_labels is a list of strings
        if metric_labels is None:
            metric_labels = ['name', 'bridge', 'vlan-ids', 'current-tagged', 'current-untagged']

        proplist = ['bridge', 'vlan-ids', 'current-tagged', 'current-untagged']

        try:
            resource = router_entry.api_connection.router_api().get_resource('/interface/bridge/vlan')
            vlan_records = resource.call('print', {'.proplist': ','.join(proplist)})

            processed = []
            for record in vlan_records:
                # Create a flat dictionary with only string values
                vid = str(record.get('vlan-ids', ''))
                br = str(record.get('bridge', ''))

                new_rec = {
                    'name': f"{br}-vlan-{vid}",
                    'bridge': br,
                    'vlan_ids': vid,
                    'current_tagged': str(record.get('current-tagged', '')),
                    'current_untagged': str(record.get('current-untagged', ''))
                }
                processed.append(new_rec)

            # Return using the base processor
            return BaseDSProcessor.trimmed_records(
                router_entry,
                router_records=processed,
                metric_labels=metric_labels,
                translation_table=translation_table,
            )
        except Exception as exc:
            print(f'Error in BridgeVlanMetricsDataSource: {exc}')
            return None
