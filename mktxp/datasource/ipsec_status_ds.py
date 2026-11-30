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


from collections import Counter
from ipaddress import ip_address, ip_network

from mktxp.datasource.base_ds import BaseDSProcessor
from mktxp.utils.units import parse_timedelta_seconds


# Only these fields are read from menus that can also hold key material
# (installed-sa: auth-key / enc-key, peer: ppk-secret on RouterOS 7).
# Every field below exists on RouterOS 6.49 and 7.x (6.49 drops all fields after an unknown one).
PEER_FIELDS = ('name', 'address', 'local-address', 'profile', 'disabled')
INSTALLED_SA_FIELDS = ('src-address', 'dst-address', 'expires-in')


class IPSecStatusMetricsDataSource:
    '''IPSec status data provider: configured peers and policies, installed SAs and error counters.
    Same API shape on RouterOS 6.49 and 7.x.
    '''

    @staticmethod
    def resource_records(router_entry, path, proplist=None):
        '''Records of an /ip/ipsec/... menu (only `proplist` fields when given), or None on error'''
        try:
            resource = router_entry.api_connection.router_api().get_resource(path)
            if proplist:
                return resource.call('print', {'.proplist': ','.join(proplist)})
            return resource.get()
        except Exception as exc:
            print(f'Error getting {path} info from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
            return None

    @staticmethod
    def peer_session_records(router_entry, peers, active_peers):
        '''Number of IKE (phase 1) sessions per enabled configured peer and state.
        'established' is always present (0 when there is none); other states only when seen.
        Disabled peers are skipped; sessions that match no enabled peer are ignored.
        '''
        enabled = [peer for peer in peers or [] if peer.get('disabled') != 'true' and peer.get('name')]

        sessions = Counter()
        for session in active_peers or []:
            peer = _matching_peer(enabled, session)
            if peer is not None:
                sessions[(peer['name'], session.get('state', 'unknown'))] += 1

        records = []
        for peer in enabled:
            states = {'established'} | {state for (name, state) in sessions if name == peer['name']}
            for state in sorted(states):
                records.append({
                    'peer': peer['name'],
                    'remote_address': _strip_prefix(peer.get('address', '')),
                    'profile': peer.get('profile', ''),
                    'state': state,
                    'sessions': sessions.get((peer['name'], state), 0),
                })
        return BaseDSProcessor.trimmed_records(
            router_entry, router_records=records,
            metric_labels=['peer', 'remote_address', 'profile', 'state', 'sessions'],
        )

    @staticmethod
    def policy_records(router_entry, policies):
        '''Per enabled, non-template policy: phase 2 SA count and phase 2 established (1/0)'''
        records = [{
            'peer': policy['peer'],
            'src_address': policy.get('src-address', ''),
            'dst_address': policy.get('dst-address', ''),
            'protocol': policy.get('protocol', ''),
            'ph2_sas': int(policy.get('ph2-count') or 0),
            'ph2_established': 1 if policy.get('ph2-state') == 'established' else 0,
        } for policy in _enabled_policies(policies)]
        return BaseDSProcessor.trimmed_records(
            router_entry, router_records=records,
            metric_labels=['peer', 'src_address', 'dst_address', 'protocol', 'ph2_sas', 'ph2_established'],
        )

    @staticmethod
    def sa_expiry_records(router_entry, policies, installed_sas):
        '''Per enabled policy and direction: the longest remaining lifetime (seconds) among its
        installed SAs, i.e. how long until traffic stops if no re-key happens.
        SAs without 'expires-in' (RouterOS 7: no traffic seen yet) are skipped, and a direction
        without any usable SA produces no record.
        '''
        expires = {}
        for sa in installed_sas or []:
            seconds = _seconds(sa.get('expires-in'))
            if seconds is None:
                continue
            key = (_strip_port(sa.get('src-address', '')), _strip_port(sa.get('dst-address', '')))
            expires[key] = max(seconds, expires.get(key, seconds))

        records = []
        for policy in _enabled_policies(policies):
            # tunnel mode SAs run between sa-src/sa-dst; transport mode between the policy addresses
            local = _strip_prefix(policy.get('sa-src-address') or policy.get('src-address', ''))
            remote = _strip_prefix(policy.get('sa-dst-address') or policy.get('dst-address', ''))
            for direction, key in (('out', (local, remote)), ('in', (remote, local))):
                if key in expires:
                    records.append({
                        'peer': policy['peer'],
                        'src_address': policy.get('src-address', ''),
                        'dst_address': policy.get('dst-address', ''),
                        'protocol': policy.get('protocol', ''),
                        'direction': direction,
                        'expires_seconds': expires[key],
                    })
        return BaseDSProcessor.trimmed_records(
            router_entry, router_records=records,
            metric_labels=['peer', 'src_address', 'dst_address', 'protocol', 'direction', 'expires_seconds'],
        )

    @staticmethod
    def error_records(router_entry, statistics):
        '''Router-wide IPSec error counters from /ip/ipsec/statistics, one record per counter'''
        records = []
        for stats in statistics or []:
            for name, value in stats.items():
                if name in ('id', '.id'):
                    continue
                try:
                    count = int(value)
                except (TypeError, ValueError):
                    continue
                records.append({'counter': name.replace('-', '_'), 'count': count})
        return BaseDSProcessor.trimmed_records(
            router_entry, router_records=records, metric_labels=['counter', 'count'],
        )


def _matching_peer(peers, session):
    '''The configured peer a session belongs to: its address range contains the session's remote
    address (exact /32, a subnet, or 0.0.0.0/0 for dynamic-IP peers). The most specific range wins;
    among equally specific ones, the peer with the session's local address wins.
    '''
    remote = session.get('remote-address', '')
    try:
        remote_ip = ip_address(remote)
    except ValueError:
        remote_ip = None

    candidates = []
    for peer in peers:
        address = peer.get('address', '')
        try:
            network = ip_network(address, strict=False)
            if remote_ip is None or remote_ip.version != network.version or remote_ip not in network:
                continue
            prefix = network.prefixlen
        except ValueError:
            # e.g. a DNS name: only an exact match counts
            if _strip_prefix(address) != remote:
                continue
            prefix = 128
        same_local = 1 if peer.get('local-address') and peer.get('local-address') == session.get('local-address') else 0
        candidates.append((prefix, same_local, peer))

    if not candidates:
        return None
    best = max(candidate[:2] for candidate in candidates)
    winners = [peer for prefix, same_local, peer in candidates if (prefix, same_local) == best]
    # still ambiguous (same range, no local address to tell them apart): don't guess
    return winners[0] if len(winners) == 1 else None


def _enabled_policies(policies):
    return [
        policy for policy in policies or []
        if policy.get('template') != 'true' and policy.get('disabled') != 'true' and policy.get('peer')
    ]


def _strip_prefix(address):
    '''203.0.113.5/32 -> 203.0.113.5'''
    return (address or '').split('/', 1)[0]


def _strip_port(address):
    '''203.0.113.5:4500 -> 203.0.113.5 (IPv4 only; IPv6 addresses are left as they are)'''
    address = address or ''
    return address.rsplit(':', 1)[0] if address.count(':') == 1 else address


def _seconds(duration):
    if not duration:
        return None
    try:
        return parse_timedelta_seconds(duration)
    except Exception:
        return None
