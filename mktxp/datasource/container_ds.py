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


def _parse_flag(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized == 'true':
            return True
        if normalized == 'false':
            return False
    return None


def _derive_status(record):
    for flag, label in (
        ('failed', 'failed'),
        ('stopping', 'stopping'),
        ('starting', 'starting'),
        ('starting-with-healthcheck', 'starting'),
        ('downloading', 'downloading'),
        ('extracting', 'extracting'),
        ('stopped', 'stopped'),
        ('unhealthy', 'unhealthy'),
    ):
        if _parse_flag(record.get(flag)) is True:
            return label

    healthy = _parse_flag(record.get('healthy'))
    if healthy is True:
        return 'healthy'
    if healthy is False:
        return 'unhealthy'

    running = _parse_flag(record.get('running'))
    if running is True:
        return 'running'
    if running is False:
        return 'stopped'

    return ''


def _normalize_container_record(record, interface_name_format):
    normalized = dict(record)
    if 'comment' in normalized and 'name' in normalized:
        normalized['name'] = format_interface_name(
            normalized['name'],
            normalized['comment'],
            interface_name_format,
        )

    # RouterOS 7.25+ replaced 'repo' with 'remote-image' and exposes boolean state flags instead of 'status'
    if not normalized.get('repo') and normalized.get('remote-image'):
        normalized['repo'] = normalized['remote-image']

    if not normalized.get('status'):
        derived = _derive_status(normalized)
        if derived:
            normalized['status'] = derived

    # RouterOS 7.25+ exposes mutually exclusive state flags (running, stopped, healthy, unhealthy)
    if _parse_flag(normalized.get('running')) is None:
        if _parse_flag(normalized.get('stopped')) is True:
            normalized['running'] = 'false'
        elif (
            _parse_flag(normalized.get('healthy')) is True
            or _parse_flag(normalized.get('unhealthy')) is True
        ):
            normalized['running'] = 'true'
    if _parse_flag(normalized.get('healthy')) is None and _parse_flag(normalized.get('unhealthy')) is True:
        normalized['healthy'] = 'false'

    return normalized


class ContainerDataSource:
    @staticmethod
    def metric_records(router_entry, metric_labels):
        metric_labels = metric_labels or []
        try:
            raw_records = router_entry.api_connection.router_api().get_resource('/container').get()
            prepared = [
                _normalize_container_record(record, router_entry.config_entry.interface_name_format)
                for record in raw_records
            ]
            return BaseDSProcessor.trimmed_records(
                router_entry, router_records=prepared, metric_labels=metric_labels
            )
        except Exception as exc:
            print(f'Error getting container info from router {router_entry.router_name}@{router_entry.config_entry.hostname}: {exc}')
            return None
