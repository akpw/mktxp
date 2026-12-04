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
import routeros_api.api_structure
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
# monkey patch via importing the module
import mktxp.flow.router_connection
from mktxp.flow.router_connection import RouterAPIConnection, RouterAPIConnectionError

@pytest.mark.parametrize("input_bytes, expected_string", [
    (b'But are these differences really that small?', 'But are these differences really that small?'),
    (b'\xe4\xbd\x86\xe6\x98\xaf\xef\xbc\x8c\xe8\xbf\x99\xe4\xba\x9b\xe5\xb7\xae\xe5\xbc\x82\xe7\x9c\x9f\xe7\x9a\x84\xe9\x82\xa3\xe4\xb9\x88\xe5\xb0\x8f\xe5\x90\x97\xef\xbc\x9f', '但是，这些差异真的那么小吗？'),
    (b'Mas ser\xc3\xa3o estas diferen\xc3\xa7as assim t\xc3\xa3o pequenas?', 'Mas serão estas diferenças assim tão pequenas?'),
    (b'\xd0\x9d\xd0\xbe \xd0\xb4\xd0\xb5\xd0\xb9\xd1\x81\xd1\x82\xd0\xb2\xd0\xb8\xd1\x82\xd0\xb5\xd0\xbb\xd1\x8c\xd0\xbd\xd0\xbe \xd0\xbb\xd0\xb8 \xd1\x8d\xd1\x82\xd0\xb8 \xd1\x80\xd0\xb0\xd0\xb7\xd0\xbb\xd0\xb8\xd1\x87\xd0\xb8\xd1\x8f \xd1\x82\xd0\xb0\xd0\xba \xd0\xbc\xd0\xb0\xd0\xbb\xd1\x8b?', 'Но действительно ли эти различия так малы?'),
    (b'\xd0\x90\xd0\xbb\xd0\xb5 \xd1\x87\xd0\xb8 \xd1\x81\xd0\xbf\xd1\x80\xd0\xb0\xd0\xb2\xd0\xb4\xd1\x96 \xd1\x86\xd1\x96 \xd0\xb2\xd1\x96\xd0\xb4\xd0\xbc\xd1\x96\xd0\xbd\xd0\xbd\xd0\xbe\xd1\x81\xd1\x82\xd1\x96 \xd1\x82\xd0\xb0\xd0\xba\xd1\x96 \xd0\xbd\xd0\xb5\xd0\xb7\xd0\xbd\xd0\xb0\xd1\x87\xd0\xbd\xd1\x96?', 'Але чи справді ці відмінності такі незначні?'),
    (b'Jsou v\xc5\xa1ak tyto rozd\xc3\xadly opravdu tak mal\xc3\xa9?', 'Jsou však tyto rozdíly opravdu tak malé?'),
    (b'\xa1\xa3', '¡£'),  # Some latin-1 characters
    (b'J\xf6rgensen', 'Jörgensen'),
    (b'fran\xe7aise', 'française'),
    (b'espa\xf1ol', 'español'),
    (b'sch\xf6n', 'schön'),
    (b'mixed content \xe4\xbd\xa0\xe5\xa5\xbd', 'mixed content 你好'),
])
def test_decode_bytes_monkey_patch(input_bytes, expected_string):
    field = routeros_api.api_structure.StringField()
    assert field.get_python_value(input_bytes) == expected_string


def _config_entry(use_ssl = True):
    return SimpleNamespace(
        hostname = '192.0.2.1',
        port = 8729,
        username = 'user',
        password = 'pass',
        credentials_file = '',
        use_ssl = use_ssl,
        no_ssl_certificate = False,
        ssl_certificate_verify = False,
        ssl_check_hostname = True,
        ssl_ca_file = '',
        plaintext_login = True,
    )


def test_router_connection_builds_fresh_ssl_context_for_each_connect_attempt():
    ctx1 = MagicMock()
    ctx2 = MagicMock()
    pool = MagicMock()
    pool.connected = False
    pool.get_api.side_effect = [Exception('ssl boom'), object()]

    with patch('mktxp.flow.router_connection.RouterOsApiPool', return_value = pool) as routeros_pool, \
         patch('mktxp.flow.router_connection.ssl.create_default_context', side_effect = [ctx1, ctx2]):
        connection = RouterAPIConnection('router-a', _config_entry())

        # SSL context should no longer be created eagerly in __init__.
        assert routeros_pool.call_args.kwargs['ssl_context'] is None

        connection._in_connect_timeout = lambda *_: False

        with pytest.raises(RouterAPIConnectionError):
            connection.connect()
        assert pool.ssl_context is ctx1

        connection.connect()
        assert pool.ssl_context is ctx2


def test_router_connection_skips_ssl_context_building_when_ssl_disabled():
    pool = MagicMock()
    pool.connected = False
    pool.get_api.return_value = object()

    with patch('mktxp.flow.router_connection.RouterOsApiPool', return_value = pool) as routeros_pool, \
         patch('mktxp.flow.router_connection.ssl.create_default_context') as create_context:
        connection = RouterAPIConnection('router-a', _config_entry(use_ssl = False))
        connection._in_connect_timeout = lambda *_: False
        connection.connect()

    create_context.assert_not_called()
    assert routeros_pool.call_args.kwargs['ssl_context'] is None


def test_leakless_default_dict_monkey_patch():
    # Verify the monkey patch is in place
    assert type(routeros_api.api_structure.default_structure).__name__ == 'LeaklessDefaultDict'

    # Verify it returns a StringField for missing keys
    struct = routeros_api.api_structure.default_structure
    field = struct['some_random_key_123']
    assert isinstance(field, routeros_api.api_structure.StringField)

    # Verify it does NOT cache the key, preventing the memory leak
    assert 'some_random_key_123' not in struct
    assert len(struct) == 0

def test_routeros_api_receive_monkey_patch():
    # Test that response_buffor_manager.clean() is called even if an exception occurs
    import routeros_api.api_communicator.base

    # Create a dummy base communicator
    class DummyBase:
        pass

    communicator = routeros_api.api_communicator.base.ApiCommunicatorBase(DummyBase())
    tag = b'123'

    # Pre-populate the buffer with a dummy response
    class DummyResponse:
        def __init__(self):
            self.done = False
            self.error = None

    communicator.response_buffor[tag] = DummyResponse()

    # Mock process_single_response to raise an exception
    communicator.process_single_response = MagicMock(side_effect=Exception('Test Exception'))

    with pytest.raises(Exception, match='Test Exception'):
        communicator.receive(tag)

    # Verify the tag was cleaned from the buffer despite the exception
    assert tag not in communicator.response_buffor


@pytest.mark.parametrize('password_bytes', [
    b's3cr3t',
    b'secret with spaces',
    b"secret'with'singlequotes",
    b'secret"with"doublequotes',
    b'both\'and"quotes',
    b'has=equals .tag=99\'sneaky',
    b'multi\nline\\slash',
])
def test_connect_masks_password_on_login_failure(capsys, password_bytes):
    from routeros_api.exceptions import RouterOsApiCommunicationError
    from routeros_api.sentence import CommandSentence

    cmd = CommandSentence(b'/', b'login', tag=b'1')
    cmd.set(b'name', b'mktxp')
    cmd.set(b'password', password_bytes)
    msg = f'Error "invalid user name or password (6)" executing command {cmd}'
    api_exc = RouterOsApiCommunicationError(msg, b'invalid user name or password (6)')

    pool = MagicMock()
    pool.connected = False
    pool.get_api.side_effect = api_exc

    with patch('mktxp.flow.router_connection.RouterOsApiPool', return_value=pool):
        connection = RouterAPIConnection('router-a', _config_entry(use_ssl=False))
        connection._in_connect_timeout = lambda *_: False

        with pytest.raises(RouterAPIConnectionError):
            connection.connect()

    out = capsys.readouterr().out
    assert 'invalid user name or password (6)' in out
    assert (
        "executing command b'/login =name=mktxp =password=*** .tag=1'" in out
        or 'executing command b"/login =name=mktxp =password=*** .tag=1"' in out
    )


def test_sanitize_error_message_handles_untagged_and_fatal_errors():
    from routeros_api.exceptions import RouterOsApiFatalCommunicationError
    from routeros_api.sentence import CommandSentence
    from mktxp.flow.router_connection import _sanitize_error_message

    untagged_cmd = CommandSentence(b'/', b'login')
    untagged_cmd.set(b'name', b'mktxp')
    untagged_cmd.set(b'password', b'untagged secret with spaces')
    fatal_exc = RouterOsApiFatalCommunicationError(f'Fatal error executing command {untagged_cmd}')

    masked = _sanitize_error_message(fatal_exc)
    assert '=password=***' in masked
    assert 'untagged' not in masked
    assert 'secret' not in masked

    assert _sanitize_error_message(TimeoutError('timed out')) == 'timed out'


def test_tcp_nodelay_monkey_patch():
    import socket
    import routeros_api.api_socket

    mock_sock = MagicMock()
    routeros_api.api_socket.set_keepalive(mock_sock, after_idle_sec=10)

    mock_sock.setsockopt.assert_any_call(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)


def test_ssl_error_queue_cleared_monkey_patch():
    import routeros_api.api_socket

    mock_sock = MagicMock()
    mock_sock.recv.return_value = b'!done'
    wrapper = routeros_api.api_socket.SocketWrapper(mock_sock)

    with patch('mktxp.flow.router_connection._clear_ssl_errors') as clear:
        wrapper.send(b'/system/identity/print')
        assert clear.call_count == 1
        assert wrapper.receive(5) == b'!done'
        assert clear.call_count == 2

    mock_sock.sendall.assert_called_once_with(b'/system/identity/print')
