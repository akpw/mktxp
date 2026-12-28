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

from mktxp.cli.config import MKTXPConfigKeys
from mktxp.collector.container_collector import ContainerCollector
from mktxp.datasource.container_ds import _normalize_container_record


def _make_router_entry(containers, custom_labels=None):
    entry = MagicMock()
    entry.router_name = 'Core-GW'
    entry.router_id = {
        MKTXPConfigKeys.ROUTERBOARD_NAME: 'Core-GW',
        MKTXPConfigKeys.ROUTERBOARD_ADDRESS: '192.0.2.1',
    }
    entry.config_entry.hostname = '192.0.2.1'
    entry.config_entry.container = True
    entry.config_entry.interface_name_format = 'name'
    entry.config_entry.custom_labels = custom_labels
    entry.api_connection.router_api.return_value.get_resource.return_value.get.return_value = containers
    return entry


def test_normalize_container_record_flags_and_comment():
    # healthcheck-status command output must never leak into the status label
    hc_record = _normalize_container_record(
        {
            'name': 'blocky',
            'comment': 'DNS Filter',
            'remote-image': 'spx01/blocky:latest',
            'healthy': 'true',
            'healthcheck-status': 'good, output: OK',
        },
        'combined',
    )
    assert hc_record['name'] == 'blocky (DNS Filter)'
    assert hc_record['repo'] == 'spx01/blocky:latest'
    assert hc_record['status'] == 'healthy'
    assert hc_record['running'] == 'true'

    # healthcheck-status alone without boolean flags leaves status and running empty
    raw_hc_only = _normalize_container_record(
        {
            'name': 'probe',
            'healthcheck-status': 'good, output: OK',
        },
        'name',
    )
    assert raw_hc_only.get('status', '') == ''
    assert 'running' not in raw_hc_only

    # stopped="true" without running derives both status="stopped" and running="false"
    stopped_record = _normalize_container_record(
        {
            'name': 'backup',
            'stopped': 'true',
        },
        'name',
    )
    assert stopped_record['status'] == 'stopped'
    assert stopped_record['running'] == 'false'

    # unhealthy takes precedence when healthy="false"
    unhealthy_record = _normalize_container_record(
        {
            'name': 'web',
            'running': 'true',
            'healthy': 'false',
        },
        'name',
    )
    assert unhealthy_record['status'] == 'unhealthy'

    # standalone state flags
    assert _normalize_container_record({'name': 'a', 'failed': 'true'}, 'name')['status'] == 'failed'
    assert _normalize_container_record({'name': 'b', 'starting-with-healthcheck': 'true'}, 'name')['status'] == 'starting'
    assert _normalize_container_record({'name': 'c', 'downloading': 'true'}, 'name')['status'] == 'downloading'
    unhealthy_flag = _normalize_container_record({'name': 'd', 'unhealthy': 'true'}, 'name')
    assert unhealthy_flag['status'] == 'unhealthy'
    assert unhealthy_flag['healthy'] == 'false'
    assert unhealthy_flag['running'] == 'true'

    # stopped takes precedence over healthy/unhealthy
    stopped_unhealthy = _normalize_container_record({'name': 'e', 'stopped': 'true', 'unhealthy': 'true'}, 'name')
    assert stopped_unhealthy['status'] == 'stopped'
    assert stopped_unhealthy['running'] == 'false'

    # empty running value falls back to healthy/stopped flags; healthy="false" alone does not infer running
    empty_running = _normalize_container_record({'name': 'f', 'running': '', 'healthy': 'true'}, 'name')
    assert empty_running['running'] == 'true'
    healthy_false_only = _normalize_container_record({'name': 'g', 'healthy': 'false'}, 'name')
    assert healthy_false_only['status'] == 'unhealthy'
    assert 'running' not in healthy_false_only


def test_container_stats_ros725_with_unlimited_stopped_and_healthcheck():
    containers = [
        {
            'name': 'mktxp',
            'remote-image': 'ghcr.io/akpw/mktxp:latest',
            'os': 'linux',
            'arch': 'arm64',
            'cpu-usage': '0.2',
            'memory-current': '33071104',
            'memory-high': 'unlimited',
            'memory-max': 'unlimited',
            'container-size': '77084225',
            'restart-count': '0',
            'running': 'true',
            'privileged': 'false',
        },
        {
            'name': 'dns-proxy',
            'remote-image': 'example/dns:1.0',
            'os': 'linux',
            'arch': 'arm64',
            'cpu-usage': '1.5',
            'memory-current': '16777216',
            'memory-high': '67108864',
            'memory-max': '134217728',
            'container-size': '20971520',
            'data-size': '4194304',
            'restart-count': '2',
            'healthy': 'true',
            'healthcheck-status': 'good, output: OK',
            # 'running' intentionally omitted as observed on ROS 7.25.3
            'privileged': 'true',
        },
        {
            'name': 'idle-job',
            'remote-image': 'example/job:1.0',
            'os': 'linux',
            'arch': 'arm64',
            'stopped': 'true',
            'privileged': 'false',
        },
    ]
    entry = _make_router_entry(containers, custom_labels='site:lab')

    with patch('mktxp.collector.container_collector.PackageMetricsDataSource.is_package_installed', return_value=True):
        families = {m.name: m.samples for m in ContainerCollector.collect(entry)}

    info_by_name = {s.labels['name']: s.labels for s in families['mktxp_container']}
    assert info_by_name['mktxp']['repo'] == 'ghcr.io/akpw/mktxp:latest'
    assert info_by_name['mktxp']['status'] == 'running'
    assert info_by_name['mktxp']['site'] == 'lab'
    assert info_by_name['dns-proxy']['status'] == 'healthy'
    assert info_by_name['idle-job']['status'] == 'stopped'

    cpu = {s.labels['name']: s.value for s in families['mktxp_container_cpu_usage_percent']}
    assert cpu == {'mktxp': 0.2, 'dns-proxy': 1.5}

    mem = {s.labels['name']: s.value for s in families['mktxp_container_memory_usage_bytes']}
    assert mem == {'mktxp': 33071104.0, 'dns-proxy': 16777216.0}

    # 'unlimited' memory limits must be omitted, not reported as 0
    mem_max = {s.labels['name']: s.value for s in families['mktxp_container_memory_limit_bytes']}
    assert mem_max == {'dns-proxy': 134217728.0}
    mem_high = {s.labels['name']: s.value for s in families['mktxp_container_memory_high_bytes']}
    assert mem_high == {'dns-proxy': 67108864.0}

    # data-size omitted when absent
    data_size = {s.labels['name']: s.value for s in families['mktxp_container_data_size_bytes']}
    assert data_size == {'dns-proxy': 4194304.0}

    size = {s.labels['name']: s.value for s in families['mktxp_container_size_bytes']}
    assert size == {'mktxp': 77084225.0, 'dns-proxy': 20971520.0}
    restarts = {s.labels['name']: s.value for s in families['mktxp_container_restart_count']}
    assert restarts == {'mktxp': 0.0, 'dns-proxy': 2.0}

    # running: mktxp=1, dns-proxy=1 (derived from healthy="true"), idle-job=0 (from stopped="true")
    running = {s.labels['name']: s.value for s in families['mktxp_container_running']}
    assert running == {'mktxp': 1, 'dns-proxy': 1, 'idle-job': 0}
    healthy = {s.labels['name']: s.value for s in families['mktxp_container_healthy']}
    assert healthy == {'dns-proxy': 1}
    privileged = {s.labels['name']: s.value for s in families['mktxp_container_privileged']}
    assert privileged == {'mktxp': 0, 'dns-proxy': 1, 'idle-job': 0}

    for sample in families['mktxp_container_cpu_usage_percent']:
        assert sample.labels['site'] == 'lab'


def test_container_legacy_ros_only_emits_info_without_zero_stats():
    containers = [
        {
            'name': 'pihole',
            'repo': 'pihole/pihole:latest',
            'os': 'linux',
            'arch': 'arm64',
            'status': 'running',
        }
    ]
    entry = _make_router_entry(containers)

    with patch('mktxp.collector.container_collector.PackageMetricsDataSource.is_package_installed', return_value=True):
        families = {m.name: m.samples for m in ContainerCollector.collect(entry)}

    assert set(families.keys()) == {'mktxp_container'}
    info_labels = families['mktxp_container'][0].labels
    assert info_labels['repo'] == 'pihole/pihole:latest'
    assert info_labels['status'] == 'running'


def test_container_collector_skips_when_disabled_or_package_missing():
    entry = _make_router_entry([{'name': 'app'}])
    entry.config_entry.container = False
    assert list(ContainerCollector.collect(entry)) == []

    entry.config_entry.container = True
    with patch('mktxp.collector.container_collector.PackageMetricsDataSource.is_package_installed', return_value=False):
        assert list(ContainerCollector.collect(entry)) == []
