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
from mktxp.datasource.interface_ds import BaseInterfaceDataSource


class EthernetStatsMetricsDataSource(BaseInterfaceDataSource):
    ''' Ethernet port statistics data provider: `/interface ethernet print stats`.
        Unlike `/interface ethernet switch port`, it also works on routers whose
        ports are not behind a switch chip (e.g. CCR1036, CCR1009, x86).
    '''
    @staticmethod
    def metric_records(router_entry):
        try:
            ethernet_records = router_entry.api_connection.router_api().get_resource('/interface/ethernet').call('print', {'stats': ''})
            ethernet_records = BaseInterfaceDataSource.rewrite_interface_names(router_entry, ethernet_records)
            # Ports of the same router can report different counters (e.g. ether1 vs qsfp28 on a CCR2216),
            # so keep the union of all fields instead of the fields of the first record.
            metric_labels = {BaseDSProcessor._normalise_keys(key) for record in ethernet_records for key in record}
            return BaseDSProcessor.trimmed_records(router_entry, router_records = ethernet_records, metric_labels = metric_labels)
        except Exception as exc:
            print(f'Error getting Ethernet stats from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
            return None
