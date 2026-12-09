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


class UPSMetricsDataSource:
    ''' UPS Metrics data provider: `/system ups print` plus `/system ups monitor <n> once` per UPS.
        Needs the RouterOS `ups` package. Without the package, with no UPS configured or with an
        empty monitor reply there are no records for that router or UPS, and the reason is logged.
    '''
    @staticmethod
    def metric_records(router_entry, *, metric_labels = None, translation_table = None):
        if metric_labels is None:
            metric_labels = []
        try:
            ups_resource = router_entry.api_connection.router_api().get_resource('/system/ups')
            ups_records = ups_resource.get()
        except Exception as exc:
            if UPSMetricsDataSource._is_missing_package(exc):
                print(f'UPS metrics are enabled, but router {router_entry.router_name}@{router_entry.config_entry.hostname} has no /system/ups (is the ups package installed and enabled?): {exc}')
                return []
            print(f'Error getting UPS info from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
            return None

        if not ups_records:
            print(f'UPS metrics are enabled, but no UPS is configured under /system/ups on router {router_entry.router_name}@{router_entry.config_entry.hostname}')
            return []

        ups_monitor_records = []
        for ups_num, ups in enumerate(ups_records):
            try:
                monitor = ups_resource.call('monitor', {'once': '', 'numbers': f'{ups_num}'})
            except Exception as exc:
                print(f'Error getting UPS monitor info for {ups.get("name")} from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
                continue
            if not monitor:
                print(f'Empty UPS monitor reply for {ups.get("name")} from router {router_entry.router_name}@{router_entry.config_entry.hostname}')
                continue

            # live values come from monitor, name and model from print
            record = dict(monitor[0])
            record['name'] = ups.get('name', record.get('name', ''))
            record['model'] = ups.get('model', record.get('model', ''))
            ups_monitor_records.append(record)

        return BaseDSProcessor.trimmed_records(router_entry, router_records = ups_monitor_records, metric_labels = metric_labels,
                                               translation_table = translation_table, translate_if_no_value = False)

    @staticmethod
    def _is_missing_package(exc):
        message = str(exc).lower()
        return 'no such command' in message or 'unknown command' in message
