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


import math

from mktxp.collector.base_collector import BaseCollector
from mktxp.datasource.container_ds import ContainerDataSource
from mktxp.datasource.package_ds import PackageMetricsDataSource


_INFO_LABELS = ['name', 'repo', 'os', 'arch', 'status']

_NUMERIC_GAUGES = (
    ('cpu_usage', 'container_cpu_usage_percent', 'Container CPU usage percentage'),
    ('memory_current', 'container_memory_usage_bytes', 'Container current memory usage in bytes'),
    ('memory_high', 'container_memory_high_bytes', 'Container soft memory limit in bytes'),
    ('memory_max', 'container_memory_limit_bytes', 'Container hard memory limit in bytes'),
    ('container_size', 'container_size_bytes', 'Container root filesystem size in bytes'),
    ('data_size', 'container_data_size_bytes', 'Container data volume size in bytes'),
    ('restart_count', 'container_restart_count', 'Number of container restarts'),
)

_BOOL_GAUGES = (
    ('running', 'container_running', 'Container running state (1 = running, 0 = stopped)'),
    ('healthy', 'container_healthy', 'Container health state (1 = healthy, 0 = unhealthy)'),
    ('privileged', 'container_privileged', 'Container privileged mode (1 = privileged, 0 = unprivileged)'),
)

_ALL_LABELS = (
    _INFO_LABELS
    + [field for field, _, _ in _NUMERIC_GAUGES]
    + [field for field, _, _ in _BOOL_GAUGES]
)


def _parse_numeric(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (ValueError, TypeError):
        return None
    return parsed if math.isfinite(parsed) else None


def _parse_bool_gauge(value):
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized == 'true':
            return 1
        if normalized == 'false':
            return 0
    return None


def _filter_parsed_records(records, field, parser):
    filtered = []
    for record in records:
        if field not in record:
            continue
        parsed = parser(record[field])
        if parsed is None:
            continue
        entry = dict(record)
        entry[field] = parsed
        filtered.append(entry)
    return filtered


class ContainerCollector(BaseCollector):
    '''Container Collector'''

    @staticmethod
    def collect(router_entry):
        if not (
            router_entry.config_entry.container
            and PackageMetricsDataSource.is_package_installed(router_entry, package_name='container')
        ):
            return

        records = ContainerDataSource.metric_records(router_entry, metric_labels=_ALL_LABELS)
        if not records:
            return

        yield BaseCollector.info_collector('container', 'Containers', records, metric_labels=_INFO_LABELS)

        for field, metric_name, doc in _NUMERIC_GAUGES:
            metric_records = _filter_parsed_records(records, field, _parse_numeric)
            if metric_records:
                yield BaseCollector.gauge_collector(metric_name, doc, metric_records, field, ['name'])

        for field, metric_name, doc in _BOOL_GAUGES:
            metric_records = _filter_parsed_records(records, field, _parse_bool_gauge)
            if metric_records:
                yield BaseCollector.gauge_collector(metric_name, doc, metric_records, field, ['name'])
