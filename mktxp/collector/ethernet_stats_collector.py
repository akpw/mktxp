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

import re

from mktxp.collector.base_collector import BaseCollector
from mktxp.datasource.ethernet_stats_ds import EthernetStatsMetricsDataSource


class EthernetStatsCollector(BaseCollector):
    ''' Ethernet port statistics collector (`/interface ethernet print stats`)

        Each Ethernet chip reports its own set of counters, so a metric is only
        exported for the ports that report it: a missing counter is never turned
        into a zero. Bytes and packets are left to the `interface` collector.
    '''

    COUNTERS = {
        # receive errors
        'rx_fcs_error': 'Received frames with a bad frame check sequence (CRC)',
        'rx_code_error': 'Received frames with a physical layer code error',
        'rx_align_error': 'Received frames with an alignment error',
        'rx_fragment': 'Received runt frames with a bad CRC',
        'rx_jabber': 'Received oversized frames with a bad CRC',
        'rx_length_error': 'Received frames with a length field mismatch',
        'rx_too_short': 'Received frames shorter than the minimum frame size',
        'rx_too_long': 'Received frames longer than the maximum frame size',
        'rx_overflow': 'Received frames dropped because the receive buffer overflowed',
        'rx_drop': 'Received frames dropped by the port',
        'rx_error_events': 'Receive error events',
        'rx_ip_header_checksum_error': 'Received packets with a bad IP header checksum',
        'rx_tcp_checksum_error': 'Received packets with a bad TCP checksum',
        'rx_udp_checksum_error': 'Received packets with a bad UDP checksum',
        # transmit errors
        'tx_fcs_error': 'Transmitted frames with a bad frame check sequence (CRC)',
        'tx_carrier_sense_error': 'Transmit attempts that lost the carrier',
        'tx_collision': 'Transmitted frames that had a collision',
        'tx_single_collision': 'Frames transmitted after a single collision',
        'tx_multiple_collision': 'Frames transmitted after multiple collisions',
        'tx_excessive_collision': 'Frames dropped after excessive collisions',
        'tx_late_collision': 'Frames that had a late collision',
        'tx_deferred': 'Frames delayed on the first transmit attempt because the medium was busy',
        'tx_excessive_deferred': 'Frames dropped after an excessive transmit delay',
        'tx_underrun': 'Transmitted frames aborted by a buffer underrun',
        'tx_too_long': 'Transmit attempts with frames longer than the maximum frame size',
        'tx_drop_packet': 'Transmit packets dropped by the port',
        'tx_drop_byte': 'Transmit bytes dropped by the port',
        # traffic by type
        'rx_unicast': 'Received unicast frames',
        'rx_broadcast': 'Received broadcast frames',
        'rx_multicast': 'Received multicast frames',
        'rx_pause': 'Received pause (flow control) frames',
        'tx_unicast': 'Transmitted unicast frames',
        'tx_broadcast': 'Transmitted broadcast frames',
        'tx_multicast': 'Transmitted multicast frames',
        'tx_pause': 'Transmitted pause (flow control) frames',
    }

    # rx-64, tx-65-127, tx-rx-1024-max, ... (keys are already normalised to underscores)
    FRAME_SIZE_FIELD = re.compile(r'^(tx_rx|rx|tx)_(\d+)(?:_(\d+|max))?$')
    # tx-queue0-packet, tx-drop-queue3-byte, ...
    TX_QUEUE_FIELD = re.compile(r'^tx_(drop_)?queue(\d+)_(packet|byte)$')

    @staticmethod
    def collect(router_entry):
        if not router_entry.config_entry.ethernet_stats:
            return

        ethernet_records = EthernetStatsMetricsDataSource.metric_records(router_entry)
        if not ethernet_records:
            return

        for field, documentation in EthernetStatsCollector.COUNTERS.items():
            records = [record for record in ethernet_records if EthernetStatsCollector._is_number(record.get(field))]
            if records:
                yield BaseCollector.counter_collector(f'ethernet_{field}', documentation, records, field, ['name'])

        frame_size_records = []
        queue_records = {}
        for record in ethernet_records:
            for field, value in record.items():
                if not EthernetStatsCollector._is_number(value):
                    continue
                match = EthernetStatsCollector.FRAME_SIZE_FIELD.match(field)
                if match:
                    direction, low, high = match.groups()
                    size = f'{low}-{high}' if high else low
                    frame_size_records.append(dict(record, direction = direction, size = size, frames = value))
                    continue
                match = EthernetStatsCollector.TX_QUEUE_FIELD.match(field)
                if match:
                    drop, queue, unit = match.groups()
                    metric = f'tx_queue_{"drop_" if drop else ""}{unit}'
                    queue_records.setdefault(metric, []).append(dict(record, queue = queue, count = value))

        if frame_size_records:
            yield BaseCollector.counter_collector('ethernet_frames_by_size', 'Frames by size in bytes and direction (tx_rx counts both directions)',
                                                    frame_size_records, 'frames', ['name', 'direction', 'size'])

        queue_documentation = {
            'tx_queue_packet': 'Packets transmitted per hardware queue',
            'tx_queue_byte': 'Bytes transmitted per hardware queue',
            'tx_queue_drop_packet': 'Transmit packets dropped per hardware queue',
            'tx_queue_drop_byte': 'Transmit bytes dropped per hardware queue',
        }
        for metric, documentation in queue_documentation.items():
            if metric in queue_records:
                yield BaseCollector.counter_collector(f'ethernet_{metric}', documentation, queue_records[metric], 'count', ['name', 'queue'])

    @staticmethod
    def _is_number(value):
        if value is None or value == '':
            return False
        try:
            float(value)
            return True
        except (TypeError, ValueError):
            return False
