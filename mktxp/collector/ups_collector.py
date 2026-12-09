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
from mktxp.datasource.ups_ds import UPSMetricsDataSource
from mktxp.utils.units import parse_ros_duration_seconds, parse_unit_value
from mktxp.utils.utils import str2bool


class UPSCollector(BaseCollector):
    ''' UPS Metrics collector (`/system ups monitor once`, needs the RouterOS `ups` package)

        The fields differ between connection types (USB HID, serial APC Smart) and UPS models,
        so a metric is only exported for the UPS units that report it.
    '''
    METRICS = [
        ('ups_on_line', 'UPS runs on line power (1) or not (0)', 'on_line'),
        ('ups_on_battery', 'UPS runs on battery (1) or not (0)', 'on_battery'),
        ('ups_battery_charge', 'UPS battery charge in percent', 'battery_charge'),
        ('ups_runtime_left_seconds', 'UPS estimated runtime left on battery in seconds', 'runtime_left'),
        ('ups_battery_voltage', 'UPS battery voltage in volts', 'battery_voltage'),
        ('ups_line_voltage', 'UPS input line voltage in volts', 'line_voltage'),
        ('ups_load', 'UPS output load in percent', 'load'),
    ]

    @staticmethod
    def collect(router_entry):
        if not router_entry.config_entry.ups:
            return

        ups_labels = ['name', 'model', 'on_line', 'on_battery', 'battery_charge', 'runtime_left',
                      'battery_voltage', 'line_voltage', 'load']
        translation_table = {
            'on_line': UPSCollector._bool,
            'on_battery': UPSCollector._bool,
            'battery_charge': parse_unit_value,
            'runtime_left': parse_ros_duration_seconds,
            'battery_voltage': parse_unit_value,
            'line_voltage': parse_unit_value,
            'load': parse_unit_value,
        }
        ups_records = UPSMetricsDataSource.metric_records(router_entry, metric_labels = ups_labels, translation_table = translation_table)
        if not ups_records:
            return

        for record in ups_records:
            # on-battery may only be reported while the UPS is on battery: derive it from on-line when it is missing
            if record.get('on_battery') is None and record.get('on_line') is not None:
                record['on_battery'] = 1 - record['on_line']

        for metric_name, documentation, metric_key in UPSCollector.METRICS:
            records = [record for record in ups_records if record.get(metric_key) is not None]
            if records:
                yield BaseCollector.gauge_collector(metric_name, documentation, records, metric_key, ['name', 'model'])

    @staticmethod
    def _bool(value):
        if value is None or value == '':
            return None
        try:
            return int(str2bool(str(value)))
        except ValueError:
            return None
