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

import os
import sys
import pytest
from unittest.mock import patch, MagicMock
from mktxp.cli.dispatch import MKTXPDispatcher


MOCK_RSC_EXPORT = """# 2026-08-14 by RouterOS 7.23.3
# model = MockRouter
/interface bridge
add name=bridge_main vlan-filtering=yes
/interface vlan
add interface=bridge_main name=vlan-mgmt vlan-id=70
/interface wifi
add name=wifi1 configuration.ssid=MockWiFi
/system script
add name=MockScript source="#\\_Script: MockScript.rsc\\n:log info \\"Mock Running\\";\\n"
/ip address
add address=192.168.1.1/24 interface=bridge_main
/ip firewall filter
add action=accept chain=input comment="Accept Established"
add action=drop chain=input comment="Drop Invalid"
/interface wireguard
add name=wg0 listen-port=13231
"""


@pytest.fixture
def mock_rsc_file(tmp_path):
    input_file = os.path.join(tmp_path, "mock_export.rsc")
    with open(input_file, 'w', encoding='utf8') as f:
        f.write(MOCK_RSC_EXPORT)
    return input_file


def test_cli_rsc_format(mock_rsc_file, tmp_path, capsys):
    out_file = os.path.join(tmp_path, "clean_export.rsc")
    test_args = ["mktxp", "rsc", "format", "-i", mock_rsc_file, "-o", out_file]

    with patch.object(sys, 'argv', test_args):
        dispatcher = MKTXPDispatcher()
        res = dispatcher.dispatch()
        assert res is True

    assert os.path.isfile(out_file)
    with open(out_file, 'r', encoding='utf8') as f:
        content = f.read()
    assert "# Section: /interface bridge" in content
    assert "/interface bridge" in content


def test_cli_rsc_split(mock_rsc_file, tmp_path, capsys):
    out_dir = os.path.join(tmp_path, "split_out")
    test_args = ["mktxp", "rsc", "split", "-i", mock_rsc_file, "-o", out_dir]

    with patch.object(sys, 'argv', test_args):
        dispatcher = MKTXPDispatcher()
        res = dispatcher.dispatch()
        assert res is True

    captured = capsys.readouterr()
    assert "Successfully split RouterOS export" in captured.out

    files = os.listdir(out_dir)
    assert "01-base.rsc" in files
    assert "02-wifi.rsc" in files
    assert "03-system.rsc" in files
    assert "04-ip.rsc" in files
    assert "06-firewall.rsc" in files
    assert "08-wireguard.rsc" in files
    assert "MockScript.rsc" not in files  # Embedded by default


def test_cli_rsc_split_extract_scripts(mock_rsc_file, tmp_path, capsys):
    out_dir = os.path.join(tmp_path, "split_out_extracted")
    test_args = ["mktxp", "rsc", "split", "-i", mock_rsc_file, "-o", out_dir, "--extract-scripts"]

    with patch.object(sys, 'argv', test_args):
        dispatcher = MKTXPDispatcher()
        res = dispatcher.dispatch()
        assert res is True

    files = os.listdir(out_dir)
    assert "MockScript.rsc" in files


@patch('mktxp.rsc.dispatcher.config_handler')
def test_cli_rsc_split_default_dir(mock_dispatch_handler, mock_rsc_file, tmp_path, capsys):
    mock_dispatch_handler.rsc_config.return_value = {"base_dir": str(tmp_path)}
    test_args = ["mktxp", "rsc", "split", "-i", mock_rsc_file]

    with patch.object(sys, 'argv', test_args):
        dispatcher = MKTXPDispatcher()
        res = dispatcher.dispatch()
        assert res is True

    # Expect folder named after file stem: mock_export
    expected_dir = os.path.join(tmp_path, "mock_export")
    assert os.path.isdir(expected_dir)
    files = os.listdir(expected_dir)
    assert "01-base.rsc" in files
    assert "06-firewall.rsc" in files


def test_cli_rsc_split_no_numbered(mock_rsc_file, tmp_path, capsys):
    out_dir = os.path.join(tmp_path, "split_no_num")
    test_args = ["mktxp", "rsc", "split", "-i", mock_rsc_file, "-o", out_dir, "--no-numbered"]

    with patch.object(sys, 'argv', test_args):
        dispatcher = MKTXPDispatcher()
        res = dispatcher.dispatch()
        assert res is True

    files = os.listdir(out_dir)
    assert "base.rsc" in files
    assert "01-base.rsc" not in files
    assert "firewall.rsc" in files


@patch('mktxp.cli.options.config_handler')
@patch('mktxp.rsc.dispatcher.config_handler')
@patch('mktxp.rsc.fetcher.SSHExportFetcher.fetch_export')
def test_cli_rsc_live_format(mock_fetch_export, mock_dispatch_handler, mock_options_handler, tmp_path, capsys):
    mock_fetch_export.return_value = MOCK_RSC_EXPORT

    mock_entry = MagicMock()
    mock_entry.hostname = "192.168.1.1"
    mock_entry.username = "admin"
    mock_entry.password = "pass"
    mock_entry.credentials_file = None

    for h in (mock_options_handler, mock_dispatch_handler):
        h.registered_entries.return_value = ["MockRouter"]
        h.config_entry.return_value = mock_entry
        h.rsc_config.return_value = {"base_dir": str(tmp_path)}

    out_file = os.path.join(tmp_path, "live_clean.rsc")
    test_args = ["mktxp", "rsc", "format", "-en", "MockRouter", "-o", out_file, "--show-sensitive"]

    with patch.object(sys, 'argv', test_args):
        dispatcher = MKTXPDispatcher()
        res = dispatcher.dispatch()
        assert res is True

    assert os.path.isfile(out_file)
    with open(out_file, 'r', encoding='utf8') as f:
        content = f.read()
    assert "# Section: /interface bridge" in content


@patch('mktxp.cli.options.config_handler')
@patch('mktxp.rsc.dispatcher.config_handler')
@patch('mktxp.rsc.fetcher.SSHExportFetcher.fetch_export')
def test_cli_rsc_live_split(mock_fetch_export, mock_dispatch_handler, mock_options_handler, tmp_path, capsys):
    mock_fetch_export.return_value = MOCK_RSC_EXPORT

    mock_entry = MagicMock()
    mock_entry.hostname = "192.168.1.1"
    mock_entry.username = "admin"
    mock_entry.password = "pass"
    mock_entry.credentials_file = None

    for h in (mock_options_handler, mock_dispatch_handler):
        h.registered_entries.return_value = ["MockRouter"]
        h.config_entry.return_value = mock_entry
        h.rsc_config.return_value = {"base_dir": str(tmp_path)}

    # Without -o, should auto-split into <base_dir>/MockRouter/
    test_args = ["mktxp", "rsc", "split", "-en", "MockRouter"]

    with patch.object(sys, 'argv', test_args):
        dispatcher = MKTXPDispatcher()
        res = dispatcher.dispatch()
        assert res is True

    target_dir = os.path.join(tmp_path, "MockRouter")
    assert os.path.isdir(target_dir)
    files = os.listdir(target_dir)
    assert "01-base.rsc" in files
    assert "06-firewall.rsc" in files


@patch('mktxp.cli.options.config_handler')
@patch('mktxp.rsc.dispatcher.config_handler')
@patch('mktxp.rsc.fetcher.SSHExportFetcher.fetch_export')
def test_cli_rsc_split_all_batch(mock_fetch_export, mock_dispatch_handler, mock_options_handler, tmp_path, capsys):
    mock_fetch_export.return_value = MOCK_RSC_EXPORT

    router_a = MagicMock(hostname="10.0.0.1", enabled=True, username="admin", password="", credentials_file=None)
    router_b = MagicMock(hostname="10.0.0.2", enabled=True, username="admin", password="", credentials_file=None)
    router_c = MagicMock(hostname="10.0.0.3", enabled=False, username="admin", password="", credentials_file=None)

    entries_map = {
        "RouterA": router_a,
        "RouterB": router_b,
        "RouterC": router_c,
    }

    for h in (mock_options_handler, mock_dispatch_handler):
        h.registered_entries.return_value = ["RouterA", "RouterB", "RouterC"]
        h.config_entry.side_effect = lambda name: entries_map.get(name)
        h.rsc_config.return_value = {"base_dir": str(tmp_path)}

    test_args = ["mktxp", "rsc", "split", "-en", "__all__"]

    with patch.object(sys, 'argv', test_args):
        dispatcher = MKTXPDispatcher()
        res = dispatcher.dispatch()
        assert res is True

    captured = capsys.readouterr()
    assert "Skipping disabled router 'RouterC'" in captured.out
    assert "[1/2] Fetching live RouterOS export from 'RouterA'" in captured.out
    assert "[2/2] Fetching live RouterOS export from 'RouterB'" in captured.out
    assert "Batch split completed: 2/2 routers succeeded." in captured.out

    assert os.path.isdir(os.path.join(tmp_path, "RouterA"))
    assert os.path.isdir(os.path.join(tmp_path, "RouterB"))
    assert not os.path.exists(os.path.join(tmp_path, "RouterC"))


@patch('mktxp.cli.options.config_handler')
@patch('mktxp.rsc.dispatcher.config_handler')
@patch('mktxp.rsc.fetcher.SSHExportFetcher.fetch_export')
def test_cli_rsc_split_all_partial_failure(mock_fetch_export, mock_dispatch_handler, mock_options_handler, tmp_path, capsys):
    mock_fetch_export.side_effect = [MOCK_RSC_EXPORT, ConnectionError("Connection refused")]

    router_a = MagicMock(hostname="10.0.0.1", enabled=True, username="admin", password="", credentials_file=None)
    router_b = MagicMock(hostname="10.0.0.2", enabled=True, username="admin", password="", credentials_file=None)

    entries_map = {"RouterA": router_a, "RouterB": router_b}

    for h in (mock_options_handler, mock_dispatch_handler):
        h.registered_entries.return_value = ["RouterA", "RouterB"]
        h.config_entry.side_effect = lambda name: entries_map.get(name)
        h.rsc_config.return_value = {"base_dir": str(tmp_path)}

    test_args = ["mktxp", "rsc", "split", "-en", "__all__"]

    with patch.object(sys, 'argv', test_args):
        dispatcher = MKTXPDispatcher()
        res = dispatcher.dispatch()
        assert res is True

    captured = capsys.readouterr()
    assert "Error fetching live export from 'RouterB': Connection refused" in captured.out
    assert "Batch split completed: 1/2 routers succeeded." in captured.out
    assert "Failed routers:" in captured.out
    assert "RouterB: Connection refused" in captured.out

    assert os.path.isdir(os.path.join(tmp_path, "RouterA"))
    assert not os.path.exists(os.path.join(tmp_path, "RouterB"))


def test_cli_rsc_split_prunes_stale_and_respects_no_prune(mock_rsc_file, tmp_path, capsys):
    out_dir = os.path.join(tmp_path, "split_prune")
    os.makedirs(out_dir, exist_ok=True)

    stale_script = os.path.join(out_dir, "DeletedScript.rsc")
    with open(stale_script, "w", encoding="utf8") as f:
        f.write("# stale\n")

    # With --no-prune, stale file is kept
    test_args_no_prune = ["mktxp", "rsc", "split", "-i", mock_rsc_file, "-o", out_dir, "--extract-scripts", "--no-prune"]
    with patch.object(sys, "argv", test_args_no_prune):
        assert MKTXPDispatcher().dispatch() is True
    captured = capsys.readouterr()
    assert os.path.isfile(stale_script)
    assert "[removed]" not in captured.out

    # By default (pruning enabled), stale file is removed and reported
    test_args_prune = ["mktxp", "rsc", "split", "-i", mock_rsc_file, "-o", out_dir, "--extract-scripts"]
    with patch.object(sys, "argv", test_args_prune):
        assert MKTXPDispatcher().dispatch() is True
    captured = capsys.readouterr()
    assert not os.path.exists(stale_script)
    assert os.path.isfile(os.path.join(out_dir, "MockScript.rsc"))
    assert "  |- [removed] DeletedScript.rsc" in captured.out


def test_cli_rsc_split_preserves_input_in_same_dir(tmp_path, capsys):
    input_file = os.path.join(tmp_path, "raw_backup.rsc")
    with open(input_file, "w", encoding="utf8") as f:
        f.write(MOCK_RSC_EXPORT)

    test_args = ["mktxp", "rsc", "split", "-i", input_file, "-o", str(tmp_path)]
    with patch.object(sys, "argv", test_args):
        assert MKTXPDispatcher().dispatch() is True

    assert os.path.isfile(input_file)
    assert os.path.isfile(os.path.join(tmp_path, "01-base.rsc"))


