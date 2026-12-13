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


import threading

from mktxp.datasource.base_ds import BaseDSProcessor
from mktxp.utils.utils import str2bool


class UPSMetricsDataSource:
    ''' UPS Metrics data provider: `/system ups print` plus `/system ups monitor <id> once` per enabled UPS.
        Needs the RouterOS `ups` package. Without the package, with no enabled UPS or with an empty
        monitor reply there are no records for that router or UPS. The reason is logged once, and
        again only when it changes, so a router waiting for the package does not log on every scrape.
    '''
    # (router name, UPS name or None for the whole router) -> last logged reason
    # shared by the parallel scrape threads, so guarded by a lock
    _reported = {}
    _reported_lock = threading.Lock()

    @staticmethod
    def metric_records(router_entry, *, metric_labels = None, translation_table = None):
        if metric_labels is None:
            metric_labels = []
        router = f'{router_entry.router_name}@{router_entry.config_entry.hostname}'
        try:
            ups_resource = router_entry.api_connection.router_api().get_resource('/system/ups')
            ups_records = ups_resource.get()
        except Exception as exc:
            if UPSMetricsDataSource._is_missing_package(exc):
                UPSMetricsDataSource._report(router_entry, None, 'no-package',
                    f'UPS metrics are enabled, but router {router} has no /system/ups (is the ups package installed and enabled?): {exc}')
                return []
            print(f'Error getting UPS info from router {router}: {exc}')
            return None

        enabled_ups = [(ups_num, ups) for ups_num, ups in enumerate(ups_records)
                       if not str2bool(ups.get('disabled'), default = False)]
        if not enabled_ups:
            UPSMetricsDataSource._report(router_entry, None, 'no-ups',
                f'UPS metrics are enabled, but no enabled UPS is configured under /system/ups on router {router}')
            return []
        UPSMetricsDataSource._clear(router_entry, None)

        ups_monitor_records = []
        for ups_num, ups in enabled_ups:
            name = ups.get('name', '')
            # select the UPS by its id rather than its position in the list
            # (routeros_api returns `.id` as `id`); the position is only a fallback
            ups_id = ups.get('id') or ups.get('.id') or f'{ups_num}'
            try:
                monitor = ups_resource.call('monitor', {'once': '', 'numbers': ups_id})
            except Exception as exc:
                print(f'Error getting UPS monitor info for {name} from router {router}: {exc}')
                continue
            if not monitor:
                UPSMetricsDataSource._report(router_entry, name, 'empty-monitor',
                    f'Empty UPS monitor reply for {name} from router {router}')
                continue
            UPSMetricsDataSource._clear(router_entry, name)

            # live values come from monitor, name and model from print
            record = dict(monitor[0])
            record['name'] = ups.get('name', record.get('name', ''))
            record['model'] = ups.get('model', record.get('model', ''))
            ups_monitor_records.append(record)

        return BaseDSProcessor.trimmed_records(router_entry, router_records = ups_monitor_records, metric_labels = metric_labels,
                                               translation_table = translation_table, translate_if_no_value = False)

    @staticmethod
    def _report(router_entry, ups_name, reason, message):
        ''' Logs why UPS metrics are missing once, and again only when the reason changes '''
        key = (router_entry.router_name, ups_name)
        with UPSMetricsDataSource._reported_lock:
            if UPSMetricsDataSource._reported.get(key) != reason:
                UPSMetricsDataSource._reported[key] = reason
                print(message)

    @staticmethod
    def _clear(router_entry, ups_name):
        ''' The reason is gone: log it again if it comes back '''
        with UPSMetricsDataSource._reported_lock:
            UPSMetricsDataSource._reported.pop((router_entry.router_name, ups_name), None)

    @staticmethod
    def _is_missing_package(exc):
        message = str(exc).lower()
        return 'no such command' in message or 'unknown command' in message
