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

from unittest.mock import MagicMock, patch

from mktxp.datasource.interface_ds import InterfaceMonitorMetricsDataSource
from mktxp.datasource.poe_ds import POEMetricsDataSource


def _make_router_entry():
    router_entry = MagicMock()
    router_entry.router_name = 'test-router'
    router_entry.config_entry.hostname = '192.168.88.1'
    router_entry.config_entry.interface_name_format = 'name'
    resource = router_entry.api_connection.router_api.return_value.get_resource.return_value
    return router_entry, resource


@patch('mktxp.datasource.interface_ds.SystemResourceMetricsDataSource.os_version', return_value='7.25.2 (stable)')
def test_interface_monitor_uses_item_id_with_dynamic_capsman_order(_):
    # Dynamic CAPsMAN interfaces can appear first in print while having higher internal IDs
    radios = {'*D': 'cap-wifi1', '*2': 'wifi1', '*3': 'wifi2'}
    monitored_ids = []

    def call(action, params):
        if action == 'print':
            assert '.id' in params['.proplist']
            return [{'id': item_id, 'name': name, 'running': 'true'} for item_id, name in radios.items()]
        monitored_ids.append(params['numbers'])
        return [{'name': radios[params['numbers']], 'registered-peers': '2'}]

    router_entry, resource = _make_router_entry()
    resource.call.side_effect = call

    with patch('mktxp.datasource.interface_ds.BaseDSProcessor.trimmed_records',
               side_effect=lambda *args, **kwargs: kwargs['router_records']):
        records = InterfaceMonitorMetricsDataSource.metric_records(router_entry, kind='wifi')

    assert monitored_ids == ['*D', '*2', '*3']
    assert [r['name'] for r in records] == ['cap-wifi1', 'wifi1', 'wifi2']
    assert all(r['registered-clients'] == '2' for r in records)


@patch('mktxp.datasource.interface_ds.SystemResourceMetricsDataSource.os_version', return_value='7.25.2 (stable)')
def test_interface_monitor_skips_vanished_dynamic_interface(_):
    def call(action, params):
        if action == 'print':
            return [
                {'id': '*D', 'name': 'cap-wifi1', 'running': 'true'},
                {'id': '*2', 'name': 'wifi1', 'running': 'true'},
            ]
        if params['numbers'] == '*D':
            raise RuntimeError('no such item')
        return [{'name': 'wifi1', 'status': 'running'}]

    router_entry, resource = _make_router_entry()
    resource.call.side_effect = call

    with patch('mktxp.datasource.interface_ds.BaseDSProcessor.trimmed_records',
               side_effect=lambda *args, **kwargs: kwargs['router_records']):
        records = InterfaceMonitorMetricsDataSource.metric_records(router_entry, kind='wifi')

    assert [r['name'] for r in records] == ['wifi1']


@patch('mktxp.datasource.interface_ds.SystemResourceMetricsDataSource.os_version', return_value='7.25.2 (stable)')
def test_interface_monitor_skips_item_without_id(_, capsys):
    monitored = []

    def call(action, params):
        if action == 'print':
            return [
                {'.id': '*9', 'name': 'ether1', 'running': 'true'},
                {'name': 'ether2', 'running': 'true'},
            ]
        monitored.append(params['numbers'])
        return [{'name': 'ether1'}]

    router_entry, resource = _make_router_entry()
    resource.call.side_effect = call

    with patch('mktxp.datasource.interface_ds.BaseDSProcessor.trimmed_records',
               side_effect=lambda *args, **kwargs: kwargs['router_records']):
        records = InterfaceMonitorMetricsDataSource.metric_records(router_entry, kind='ethernet')

    assert monitored == ['*9']
    assert [r['name'] for r in records] == ['ether1']
    assert 'without .id' in capsys.readouterr().out


def test_poe_monitor_uses_id_skips_missing_id_and_isolates_errors(capsys):
    monitored = []

    def call(action, params):
        if action == 'print':
            return [{'name': 'ether1'}, {'name': 'ether2'}, {'name': 'ether3'}, {'name': 'ether4'}]
        monitored.append(params['numbers'])
        if params['numbers'] == '*8':
            raise RuntimeError('no such item')
        return [{'poe_out_status': 'powered-on'}]

    router_entry, resource = _make_router_entry()
    resource.get.return_value = [
        {'id': '*7', 'name': 'ether1'},
        {'.id': '*8', 'name': 'ether2'},
        {'name': 'ether3'},
        {'id': '*A', 'name': 'ether4'},
    ]
    resource.call.side_effect = call

    with patch('mktxp.datasource.poe_ds.BaseDSProcessor.trimmed_records',
               side_effect=lambda *args, **kwargs: kwargs['router_records']):
        records = POEMetricsDataSource.metric_records(router_entry)

    assert monitored == ['*7', '*8', '*A']
    by_name = {r['name']: r for r in records}
    assert by_name['ether1']['poe_out_status'] == 'powered-on'
    assert 'poe_out_status' not in by_name['ether2']
    assert 'poe_out_status' not in by_name['ether3']
    assert by_name['ether4']['poe_out_status'] == 'powered-on'
    out = capsys.readouterr().out
    assert 'without .id' in out
    assert 'no such item' in out
