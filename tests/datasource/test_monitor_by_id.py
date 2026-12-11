from unittest.mock import MagicMock, patch

from mktxp.datasource.interface_ds import InterfaceMonitorMetricsDataSource
from mktxp.datasource.poe_ds import POEMetricsDataSource


def _router_entry(call):
    router_entry = MagicMock()
    resource = router_entry.api_connection.router_api.return_value.get_resource.return_value
    resource.call.side_effect = call
    return router_entry, resource


@patch('mktxp.datasource.interface_ds.SystemResourceMetricsDataSource.os_version', return_value='7.25.2 (stable)')
def test_interface_monitor_addresses_items_by_id(_):
    # print order differs from internal ID order, as with dynamic CAPsMAN interfaces
    radios = {'*D': 'cap-wifi1', '*2': 'wifi1'}

    def call(action, params):
        if action == 'print':
            return [{'id': item_id, 'name': name, 'running': 'true'} for item_id, name in radios.items()]
        return [{'name': radios[params['numbers']]}]

    router_entry, _ = _router_entry(call)
    with patch('mktxp.datasource.interface_ds.BaseDSProcessor.trimmed_records',
               side_effect=lambda *args, **kwargs: kwargs['router_records']):
        records = InterfaceMonitorMetricsDataSource.metric_records(router_entry, kind='wifi')

    assert [record['name'] for record in records] == ['cap-wifi1', 'wifi1']


def test_poe_monitor_addresses_ports_by_id():
    monitored = []

    def call(action, params):
        if action == 'print':
            return [{'name': 'ether1'}]
        monitored.append(params['numbers'])
        return [{}]

    router_entry, resource = _router_entry(call)
    resource.get.return_value = [{'id': '*7', 'name': 'ether1'}]
    with patch('mktxp.datasource.poe_ds.BaseDSProcessor.trimmed_records',
               side_effect=lambda *args, **kwargs: kwargs['router_records']):
        POEMetricsDataSource.metric_records(router_entry)

    assert monitored == ['*7']
