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
from mktxp.flow.processor.enrichment import format_interface_name


class IPSecMetricsDataSource:
    """IPSec Metrics data provider"""
    @staticmethod
    def active_peer_records(router_entry):
        '''Raw /ip/ipsec/active-peers records (with stats), or None on error'''
        try:
            return router_entry.api_connection.router_api().get_resource('/ip/ipsec/active-peers').call('print', {'stats': ''})
        except Exception as exc:
            print(f'Error getting IPSec active-peers info from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
            return None

    @staticmethod
    def metric_records(router_entry, *, metric_labels=None, translation_table=None, active_peers=None):
        '''`active_peers`: raw active-peers records already read in this scrape; read here when omitted'''
        if metric_labels is None:
            metric_labels = []
        if active_peers is None:
            active_peers = IPSecMetricsDataSource.active_peer_records(router_entry)
            if active_peers is None:
                return None

        try:
            # Keep established sessions only (rows without uptime are expired / not yet established and
            # would overwrite the established row of the same peer, as metrics keep the last record per label set),
            # once per IKE SA. The SA is identified by its SPI pair: 'id' is not unique, on RouterOS 6 it holds
            # the IKEv2 remote identity for some peers.
            # Work on copies: the raw records may be shared with the IPSec status metrics.
            ipsec_records = []
            seen_sas = set()
            for record in active_peers:
                if not record.get('uptime'):
                    continue
                sa_key = (record.get('spii'), record.get('spir'))
                if sa_key != (None, None):
                    if sa_key in seen_sas:
                        continue
                    seen_sas.add(sa_key)
                ipsec_records.append(dict(record))

            for record in ipsec_records:
                # Format name with comment using centralized function; a peer without a name is named by its comment
                if 'comment' in record:
                    record['name'] = format_interface_name(
                        record.get('name') or record['comment'],
                        record['comment'],
                        router_entry.config_entry.interface_name_format
                    )

            return BaseDSProcessor.trimmed_records(router_entry, router_records=ipsec_records,
                                                   metric_labels=metric_labels, translation_table=translation_table)
        except Exception as exc:
            print(f'Error processing IPSec active-peers info from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
            return None
