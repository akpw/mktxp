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


_DIRECTIONAL_SIMPLE_QUEUE_FIELDS = frozenset({
    'queue',
    'limit_at',
    'max_limit',
    'priority',
    'bytes',
    'packets',
    'queued_bytes',
    'queued_packets',
    'dropped',
    'rate',
    'packet_rate',
    'burst_limit',
    'burst_threshold',
    'burst_time',
})


def _split_directional_fields(record):
    expanded = {}
    for key, value in record.items():
        if key in _DIRECTIONAL_SIMPLE_QUEUE_FIELDS and isinstance(value, str):
            parts = value.split('/')
            if len(parts) == 2:
                expanded[f'{key}_up'] = parts[0]
                expanded[f'{key}_down'] = parts[1]
                continue
        expanded[key] = value
    return expanded


class QueueMetricsDataSource:
    ''' Queue Metrics data provider
    '''
    @staticmethod
    def metric_records(router_entry, *, metric_labels = None, kind = 'tree'):
        if metric_labels is None:
            metric_labels = []
        try:
            queue_records = router_entry.api_connection.router_api().get_resource(f'/queue/{kind}/').get()
            queue_records = BaseDSProcessor.trimmed_records(router_entry, router_records = queue_records, metric_labels = metric_labels)
        except Exception as exc:
            print(f'Error getting queue ({kind}) info from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
            return None

        if kind == 'tree':
            return queue_records

        return [_split_directional_fields(record) for record in queue_records]
