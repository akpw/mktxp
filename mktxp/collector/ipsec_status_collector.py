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
from mktxp.datasource.ipsec_status_ds import IPSecStatusMetricsDataSource, PEER_FIELDS, INSTALLED_SA_FIELDS


class IPSecStatusCollector(BaseCollector):
    '''IPSec status metrics per configured peer and policy (IKE sessions, phase 2 SAs, SA lifetimes, errors).
    Called from IPSecCollector with the /ip/ipsec/active-peers records it already read in this scrape.
    Enabled with `ipsec_status = True` (in addition to `ipsec = True`).
    '''

    @staticmethod
    def collect(router_entry, active_peers):
        '''`active_peers`: raw active-peers records read in this scrape, or None if that read failed'''
        if not (router_entry.config_entry.ipsec and router_entry.config_entry.ipsec_status):
            return

        # small menus, each one optional for the others
        records = IPSecStatusMetricsDataSource.resource_records
        peers = records(router_entry, '/ip/ipsec/peer', PEER_FIELDS)
        policies = records(router_entry, '/ip/ipsec/policy')
        installed_sas = records(router_entry, '/ip/ipsec/installed-sa', INSTALLED_SA_FIELDS)
        statistics = records(router_entry, '/ip/ipsec/statistics')

        # a failed active-peers read would make every peer look down, so skip sessions then
        if peers is not None and active_peers is not None:
            session_records = IPSecStatusMetricsDataSource.peer_session_records(router_entry, peers, active_peers)
            if session_records:
                yield BaseCollector.gauge_collector(
                    'ipsec_peer_ike_sessions',
                    'Number of IKE (phase 1) sessions per enabled configured peer and state; established is always reported',
                    session_records, 'sessions', ['peer', 'remote_address', 'profile', 'state']
                )

        if policies is not None:
            policy_labels = ['peer', 'src_address', 'dst_address', 'protocol']
            policy_records = IPSecStatusMetricsDataSource.policy_records(router_entry, policies)
            if policy_records:
                yield BaseCollector.gauge_collector(
                    'ipsec_policy_ph2_sas', 'Number of phase 2 SAs installed for the policy (2 = one per direction, 4 during re-key)',
                    policy_records, 'ph2_sas', policy_labels
                )
                yield BaseCollector.gauge_collector(
                    'ipsec_policy_ph2_established', 'Whether the policy has an established phase 2 (1/0)',
                    policy_records, 'ph2_established', policy_labels
                )

            if installed_sas is not None:
                expiry_records = IPSecStatusMetricsDataSource.sa_expiry_records(router_entry, policies, installed_sas)
                if expiry_records:
                    yield BaseCollector.gauge_collector(
                        'ipsec_policy_sa_expires_seconds', 'Longest remaining lifetime among the policy SAs per direction, in seconds',
                        expiry_records, 'expires_seconds', policy_labels + ['direction']
                    )

        if statistics is not None:
            error_records = IPSecStatusMetricsDataSource.error_records(router_entry, statistics)
            if error_records:
                yield BaseCollector.counter_collector(
                    'ipsec_errors', 'Router-wide IPSec error counters from /ip/ipsec/statistics',
                    error_records, 'count', ['counter']
                )
