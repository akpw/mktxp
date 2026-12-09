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

import pytest
from configobj import ConfigObj
from mktxp.cli.config import MKTXPConfigHandler, MKTXPConfigKeys, CustomConfig
from mktxp.datasource.base_ds import BaseDSProcessor

def test_default_config_no_new_keys(tmpdir):
    mktxp_conf_path = tmpdir.join("mktxp.conf")
    _mktxp_conf_path = tmpdir.join("_mktxp.conf")

    config = ConfigObj(str(mktxp_conf_path))
    config['default'] = {}
    for key in MKTXPConfigKeys.BOOLEAN_KEYS_YES.union(MKTXPConfigKeys.BOOLEAN_KEYS_NO):
        config['default'][key] = 'False'
    for key in MKTXPConfigKeys.STR_KEYS:
        config['default'][key] = "some_value"
    config['default'][MKTXPConfigKeys.PORT_KEY] = '1234'
    config.write()

    _mktxp_conf_path.write("""
[MKTXP]
verbose_mode = False
""")

    handler = MKTXPConfigHandler()
    handler(os_config=CustomConfig(str(tmpdir)))

    final_config = ConfigObj(str(mktxp_conf_path))
    assert MKTXPConfigKeys.MKTXP_LATEST_DEFAULT_ENTRY_KEY not in final_config

def test_default_config_with_new_key(tmpdir):
    mktxp_conf_path = tmpdir.join("mktxp.conf")
    _mktxp_conf_path = tmpdir.join("_mktxp.conf")
    mktxp_conf_path.write("""
[default]
# health key is missing
""")
    _mktxp_conf_path.write("""
[MKTXP]
verbose_mode = False
""")

    handler = MKTXPConfigHandler()
    handler(os_config=CustomConfig(str(tmpdir)))

    final_config = ConfigObj(str(mktxp_conf_path))
    assert MKTXPConfigKeys.MKTXP_LATEST_DEFAULT_ENTRY_KEY in final_config
    assert 'health' in final_config[MKTXPConfigKeys.MKTXP_LATEST_DEFAULT_ENTRY_KEY]
    assert final_config[MKTXPConfigKeys.MKTXP_LATEST_DEFAULT_ENTRY_KEY].as_bool('health') is True
    assert 'health' not in final_config['default']

def test_default_config_key_in_new_section(tmpdir):
    mktxp_conf_path = tmpdir.join("mktxp.conf")
    _mktxp_conf_path = tmpdir.join("_mktxp.conf")

    config = ConfigObj()
    config.filename = str(mktxp_conf_path)
    config['default'] = {}
    for key in MKTXPConfigKeys.BOOLEAN_KEYS_YES.union(MKTXPConfigKeys.BOOLEAN_KEYS_NO):
        if key != 'health':
            config['default'][key] = 'False'
    for key in MKTXPConfigKeys.STR_KEYS:
        config['default'][key] = "some_value"
    config['default'][MKTXPConfigKeys.PORT_KEY] = '1234'

    config[MKTXPConfigKeys.MKTXP_LATEST_DEFAULT_ENTRY_KEY] = {
        'health': 'True'
    }
    config.write()

    _mktxp_conf_path.write("""
[MKTXP]
verbose_mode = False
""")

    handler = MKTXPConfigHandler()
    handler(os_config=CustomConfig(str(tmpdir)))

    final_config = ConfigObj(str(mktxp_conf_path))
    assert 'health' in final_config[MKTXPConfigKeys.MKTXP_LATEST_DEFAULT_ENTRY_KEY]
    assert final_config[MKTXPConfigKeys.MKTXP_LATEST_DEFAULT_ENTRY_KEY].as_bool('health') is True

def test_system_config_no_new_keys(tmpdir):
    mktxp_conf_path = tmpdir.join("mktxp.conf")
    _mktxp_conf_path = tmpdir.join("_mktxp.conf")
    mktxp_conf_path.write("[default]")

    config = ConfigObj(str(_mktxp_conf_path))
    config['MKTXP'] = {}
    for key in MKTXPConfigKeys.MKTXP_INT_KEYS:
        config['MKTXP'][key] = '123'
    for key in MKTXPConfigKeys.MKTXP_STR_KEYS:
        config['MKTXP'][key] = '1.1.1.1'
    for key in MKTXPConfigKeys.SYSTEM_BOOLEAN_KEYS_YES.union(MKTXPConfigKeys.SYSTEM_BOOLEAN_KEYS_NO):
        config['MKTXP'][key] = 'False'
    config['MKTXP'][MKTXPConfigKeys.LISTEN_KEY] = "0.0.0.0:1234"
    config.write()

    handler = MKTXPConfigHandler()
    handler(os_config=CustomConfig(str(tmpdir)))

    final_config = ConfigObj(str(_mktxp_conf_path))
    assert MKTXPConfigKeys.MKTXP_LATEST_SYSTEM_ENTRY_KEY not in final_config

def test_system_config_with_new_key(tmpdir):
    mktxp_conf_path = tmpdir.join("mktxp.conf")
    _mktxp_conf_path = tmpdir.join("_mktxp.conf")
    mktxp_conf_path.write("[default]")
    _mktxp_conf_path.write("""
[MKTXP]
# verbose_mode is missing
""")

    handler = MKTXPConfigHandler()
    handler(os_config=CustomConfig(str(tmpdir)))

    final_config = ConfigObj(str(_mktxp_conf_path))
    assert MKTXPConfigKeys.MKTXP_LATEST_SYSTEM_ENTRY_KEY in final_config
    assert 'verbose_mode' in final_config[MKTXPConfigKeys.MKTXP_LATEST_SYSTEM_ENTRY_KEY]
    assert final_config[MKTXPConfigKeys.MKTXP_LATEST_SYSTEM_ENTRY_KEY].as_bool('verbose_mode') is False
    assert 'verbose_mode' not in final_config['MKTXP']

def test_system_config_key_in_new_section(tmpdir):
    mktxp_conf_path = tmpdir.join("mktxp.conf")
    _mktxp_conf_path = tmpdir.join("_mktxp.conf")
    mktxp_conf_path.write("[default]")

    config = ConfigObj(str(_mktxp_conf_path))
    config['MKTXP'] = {}
    for key in MKTXPConfigKeys.MKTXP_INT_KEYS:
        config['MKTXP'][key] = '123'
    for key in MKTXPConfigKeys.SYSTEM_BOOLEAN_KEYS_YES.union(MKTXPConfigKeys.SYSTEM_BOOLEAN_KEYS_NO):
        if key != 'verbose_mode':
            config['MKTXP'][key] = 'False'
    config['MKTXP'][MKTXPConfigKeys.LISTEN_KEY] = "0.0.0.0:1234"

    config[MKTXPConfigKeys.MKTXP_LATEST_SYSTEM_ENTRY_KEY] = {
        'verbose_mode': 'False'
    }
    config.write()

    handler = MKTXPConfigHandler()
    handler(os_config=CustomConfig(str(tmpdir)))

    final_config = ConfigObj(str(_mktxp_conf_path))
    assert 'verbose_mode' in final_config[MKTXPConfigKeys.MKTXP_LATEST_SYSTEM_ENTRY_KEY]
    assert final_config[MKTXPConfigKeys.MKTXP_LATEST_SYSTEM_ENTRY_KEY].as_bool('verbose_mode') is False

def test_wireguard_peer_key_registration():
    assert MKTXPConfigKeys.FE_WG_PEER_KEY == 'wireguard_peers'
    assert MKTXPConfigKeys.FE_WG_PEER_KEY in MKTXPConfigKeys.BOOLEAN_KEYS_NO

def test_routerboard_key_registration():
    assert MKTXPConfigKeys.FE_ROUTERBOARD_KEY == 'routerboard'
    assert MKTXPConfigKeys.FE_ROUTERBOARD_KEY in MKTXPConfigKeys.BOOLEAN_KEYS_NO

def test_ipsec_status_key_is_disabled_by_default(tmpdir):
    assert MKTXPConfigKeys.FE_IPSEC_STATUS_KEY == 'ipsec_status'
    assert MKTXPConfigKeys.FE_IPSEC_STATUS_KEY in MKTXPConfigKeys.BOOLEAN_KEYS_NO

    # an existing config without the key gets it as False
    mktxp_conf_path = tmpdir.join("mktxp.conf")
    _mktxp_conf_path = tmpdir.join("_mktxp.conf")
    mktxp_conf_path.write("""
[default]
ipsec = True
""")
    _mktxp_conf_path.write("""
[MKTXP]
verbose_mode = False
""")

    handler = MKTXPConfigHandler()
    handler(os_config=CustomConfig(str(tmpdir)))

    final_config = ConfigObj(str(mktxp_conf_path))
    assert final_config[MKTXPConfigKeys.MKTXP_LATEST_DEFAULT_ENTRY_KEY].as_bool('ipsec_status') is False

def test_ethernet_stats_key_is_disabled_by_default(tmpdir):
    assert MKTXPConfigKeys.FE_ETHERNET_STATS_KEY == 'ethernet_stats'
    assert MKTXPConfigKeys.FE_ETHERNET_STATS_KEY in MKTXPConfigKeys.BOOLEAN_KEYS_NO

    # an existing config without the key gets it as False
    mktxp_conf_path = tmpdir.join("mktxp.conf")
    _mktxp_conf_path = tmpdir.join("_mktxp.conf")
    mktxp_conf_path.write("""
[default]
interface = True
""")
    _mktxp_conf_path.write("""
[MKTXP]
verbose_mode = False
""")

    handler = MKTXPConfigHandler()
    handler(os_config=CustomConfig(str(tmpdir)))

    final_config = ConfigObj(str(mktxp_conf_path))
    assert final_config[MKTXPConfigKeys.MKTXP_LATEST_DEFAULT_ENTRY_KEY].as_bool('ethernet_stats') is False

def test_ups_key_is_disabled_by_default(tmpdir):
    assert MKTXPConfigKeys.FE_UPS_KEY == 'ups'
    assert MKTXPConfigKeys.FE_UPS_KEY in MKTXPConfigKeys.BOOLEAN_KEYS_NO

    # an existing config without the key gets it as False
    mktxp_conf_path = tmpdir.join("mktxp.conf")
    _mktxp_conf_path = tmpdir.join("_mktxp.conf")
    mktxp_conf_path.write("""
[default]
interface = True
""")
    _mktxp_conf_path.write("""
[MKTXP]
verbose_mode = False
""")

    handler = MKTXPConfigHandler()
    handler(os_config=CustomConfig(str(tmpdir)))

    final_config = ConfigObj(str(mktxp_conf_path))
    assert final_config[MKTXPConfigKeys.MKTXP_LATEST_DEFAULT_ENTRY_KEY].as_bool('ups') is False

def test_config_entry_reader_fallback(tmpdir):
    """Test edge cases"""
    mktxp_conf_path = tmpdir.join("mktxp.conf")
    _mktxp_conf_path = tmpdir.join("_mktxp.conf")

    mktxp_conf_path.write("""
[default]
""")
    # Missing compact_default_conf_values from [MKTXP], placed in [new_system_parameters]
    _mktxp_conf_path.write("""
[MKTXP]
verbose_mode = False

[new_system_parameters]
compact_default_conf_values = False
""")

    handler = MKTXPConfigHandler()
    handler(os_config=CustomConfig(str(tmpdir)))

    entry = handler.config_entry('default')
    assert entry is not None

def test_config_entry_compaction(tmpdir):
    """Test that config compaction successfully removes redundant default keys
    from router entries when compact_default_conf_values is True."""
    mktxp_conf_path = tmpdir.join("mktxp.conf")
    _mktxp_conf_path = tmpdir.join("_mktxp.conf")

    mktxp_conf_path.write("""
[default]
    hostname = localhost
    health = True

[Router1]
    hostname = 10.0.0.1
    health = True
    installed_packages = False
""")

    # Enable compaction
    _mktxp_conf_path.write("""
[MKTXP]
compact_default_conf_values = True
""")

    handler = MKTXPConfigHandler()
    handler(os_config=CustomConfig(str(tmpdir)))

    # Parsing the entry triggers compaction
    handler.config_entry('Router1')

    # Read the updated config from disk
    final_config = ConfigObj(str(mktxp_conf_path))

    # 'health' should be removed from Router1 because it matches the default (True)
    assert 'health' not in final_config['Router1']

    # 'installed_packages' should be kept because it differs from the default (True)
    assert 'installed_packages' in final_config['Router1']
    assert final_config['Router1'].as_bool('installed_packages') is False


def test_relative_credentials_and_ssl_paths_resolved(tmpdir, monkeypatch):
    """Test that relative credentials_file and ssl_ca_file are resolved relative to config dir,
    and tildes and environment variables are expanded."""
    import os
    mktxp_conf_path = tmpdir.join("mktxp.conf")
    _mktxp_conf_path = tmpdir.join("_mktxp.conf")

    mktxp_conf_path.write("""
[default]
    credentials_file = secrets.yml
    ssl_ca_file = ./certs/ca.crt

[Router1]
    hostname = 10.0.0.1

[Router2]
    hostname = 10.0.0.2
    credentials_file = custom_secrets.yml

[Router3]
    hostname = 10.0.0.3
    credentials_file = ~/my_secrets.yml

[Router4]
    hostname = 10.0.0.4
    credentials_file = $MY_CUSTOM_DIR/secrets.yml
""")
    _mktxp_conf_path.write("""
[MKTXP]
verbose_mode = False
""")

    monkeypatch.setenv("MY_CUSTOM_DIR", "/custom/env/dir")

    handler = MKTXPConfigHandler()
    handler(os_config=CustomConfig(str(tmpdir)))

    # Router1 inherits default relative credentials_file and ssl_ca_file
    r1 = handler.config_entry('Router1')
    assert r1.credentials_file == str(tmpdir.join("secrets.yml"))
    assert r1.ssl_ca_file == str(tmpdir.join("certs/ca.crt"))

    # Router2 overrides with own relative path
    r2 = handler.config_entry('Router2')
    assert r2.credentials_file == str(tmpdir.join("custom_secrets.yml"))

    # Router3 uses tilde expansion
    r3 = handler.config_entry('Router3')
    assert r3.credentials_file == os.path.expanduser("~/my_secrets.yml")

    # Router4 uses environment variable expansion
    r4 = handler.config_entry('Router4')
    assert r4.credentials_file == "/custom/env/dir/secrets.yml"


def test_empty_credentials_file_remains_empty(tmpdir):
    """Test that empty, whitespace, or none credentials_file resolves to empty string."""
    mktxp_conf_path = tmpdir.join("mktxp.conf")
    _mktxp_conf_path = tmpdir.join("_mktxp.conf")

    mktxp_conf_path.write("""
[default]
    credentials_file = ""
    ssl_ca_file = ""

[Router1]
    hostname = 10.0.0.1
    credentials_file = none
""")
    _mktxp_conf_path.write("""
[MKTXP]
verbose_mode = False
""")

    handler = MKTXPConfigHandler()
    handler(os_config=CustomConfig(str(tmpdir)))

    r_def = handler.config_entry('default')
    assert r_def.credentials_file == ""
    assert r_def.ssl_ca_file == ""

    r1 = handler.config_entry('Router1')
    assert r1.credentials_file == ""

def test_ospf_routes_key_is_disabled_by_default(tmpdir):
    assert MKTXPConfigKeys.FE_OSPF_ROUTES_KEY == 'ospf_routes'
    assert MKTXPConfigKeys.FE_OSPF_ROUTES_KEY in MKTXPConfigKeys.BOOLEAN_KEYS_NO

    # an existing config without the key gets it as False
    mktxp_conf_path = tmpdir.join("mktxp.conf")
    _mktxp_conf_path = tmpdir.join("_mktxp.conf")
    mktxp_conf_path.write("""
[default]
ospf = True
""")
    _mktxp_conf_path.write("""
[MKTXP]
verbose_mode = False
""")

    handler = MKTXPConfigHandler()
    handler(os_config=CustomConfig(str(tmpdir)))

    final_config = ConfigObj(str(mktxp_conf_path))
    assert final_config[MKTXPConfigKeys.MKTXP_LATEST_DEFAULT_ENTRY_KEY].as_bool('ospf_routes') is False
