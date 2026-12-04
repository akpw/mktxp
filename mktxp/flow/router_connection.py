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


import re
import ssl
import socket
import collections
from datetime import datetime
from mktxp.cli.config import config_handler
import functools
import yaml

# 🐒🐒 MONKEY PATCH ZONE 🐒🐒
# 1. The RouterOS-api implicitly assumes that the API response is UTF-8 encoded,
#    but Mikrotik often uses latin-1, so monkey-patching StringField to fallback to latin-1 as needed
MIKROTIK_ENCODING = 'latin-1'
import routeros_api.api_structure
def _decode_bytes(bytes_to_decode):
    try:
        return bytes_to_decode.decode('utf-8')
    except UnicodeDecodeError:
        return bytes_to_decode.decode(MIKROTIK_ENCODING)
routeros_api.api_structure.StringField.get_python_value = lambda _, bytes:  _decode_bytes(bytes)

# 2. The upstream library uses `collections.defaultdict(StringField)` which caches every unique
#    key returned by the router, causing an unbounded memory leak. Monkey-patching it with LeaklessDefaultDict
class LeaklessDefaultDict(dict):
    def __missing__(self, key):
        return routeros_api.api_structure.StringField()
routeros_api.api_structure.default_structure = LeaklessDefaultDict()

# 3. The upstream library's ApiCommunicatorBase.receive method does not seem to clean up the
#    asynchronous response buffer if an exception (like a parsing error) occurs.
#    Monkey-patching it to ensure clean() is called in a finally block to prevent memory leaks.
import routeros_api.api_communicator.base
original_receive = routeros_api.api_communicator.base.ApiCommunicatorBase.receive
def _patched_receive(self, tag):
    response_buffor_manager = routeros_api.api_communicator.base.AsynchronousResponseBufforManager(self, tag)
    try:
        while not response_buffor_manager.done:
            response_buffor_manager.step_to_finish_response()
    finally:
        response_buffor_manager.clean()

    response = response_buffor_manager.response
    if response.error:
        raise response.error_as_exception
    else:
        return response
routeros_api.api_communicator.base.ApiCommunicatorBase.receive = _patched_receive

# 4. Enable TCP_NODELAY on RouterOS API sockets to avoid Nagle + delayed-ACK stalls
#    caused by routeros_api sending each API sentence word in a separate socket.send() call.
import routeros_api.api_socket
_original_set_keepalive = routeros_api.api_socket.set_keepalive
def _patched_set_keepalive(sock, *args, **kwargs):
    _original_set_keepalive(sock, *args, **kwargs)
    if hasattr(socket, 'TCP_NODELAY'):
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
routeros_api.api_socket.set_keepalive = _patched_set_keepalive

# 5. CPython does not clear the per-thread OpenSSL error queue before SSL reads / writes (python/cpython#148594):
#    a stale error left on an HTTP server thread (e.g. after a timeout) fails every API-SSL read on that thread,
#    so each scrape it serves drops all router connections. Clearing the queue before each send / receive.
import ctypes
try:
    _clear_ssl_errors = ctypes.CDLL(ssl._ssl.__file__).ERR_clear_error
    _clear_ssl_errors.argtypes = []
    _clear_ssl_errors.restype = None
except (AttributeError, OSError):
    _clear_ssl_errors = lambda: None
_original_socket_send = routeros_api.api_socket.SocketWrapper.send
_original_socket_receive = routeros_api.api_socket.SocketWrapper.receive
def _patched_socket_send(self, bytes):
    _clear_ssl_errors()
    return _original_socket_send(self, bytes)
def _patched_socket_receive(self, length):
    _clear_ssl_errors()
    return _original_socket_receive(self, length)
routeros_api.api_socket.SocketWrapper.send = _patched_socket_send
routeros_api.api_socket.SocketWrapper.receive = _patched_socket_receive

# done with patching hopefully, moving on
from routeros_api import RouterOsApiPool
from routeros_api.exceptions import RouterOsApiCommunicationError

_PASSWORD_TAGGED_CMD_RE = re.compile(r"=password=.*(?= \.tag=[^ '\"]*\\?['\"])", re.DOTALL)
_PASSWORD_UNTAGGED_CMD_RE = re.compile(r"=password=.*?(?=\\?['\"](?:, b?['\"]|$))", re.DOTALL)
_PASSWORD_FALLBACK_RE = re.compile(r"=password=[^ '\"]*")


def _sanitize_error_message(exc):
    """Mask router passwords embedded in RouterOS API exception messages."""
    if isinstance(exc, RouterOsApiCommunicationError) and exc.args:
        message = str(exc.args[0])
    else:
        message = str(exc)

    for pattern in (_PASSWORD_TAGGED_CMD_RE, _PASSWORD_UNTAGGED_CMD_RE):
        masked, count = pattern.subn('=password=***', message)
        if count:
            return masked

    return _PASSWORD_FALLBACK_RE.sub('=password=***', message)

class RouterAPIConnectionError(Exception):
    pass

def check_connected(func):
    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        if not self.is_connected():
            raise RouterAPIConnectionError(f'No network connection to router: {self.router_name}@{self.config_entry.hostname}')
        else:
            return func(self, *args, **kwargs)
    return wrapper

class RouterAPIConnection:
    ''' Base wrapper interface for the routeros_api library
    '''
    def __init__(self, router_name, config_entry):
        self.router_name = router_name
        self.config_entry = config_entry
        self.last_failure_timestamp = self.successive_failure_count = 0

        username = self.config_entry.username
        password = self.config_entry.password
        if self.config_entry.credentials_file:
            with open(self.config_entry.credentials_file, 'r') as file:
                try:
                    credentials = yaml.safe_load(file)
                    if not isinstance(credentials, dict):
                        raise yaml.YAMLError("Credentials file is not a valid key-value map.")
                except yaml.YAMLError as e:
                    print(f"Error parsing credentials file: {e}\nCheck that it is valid YAML (e.g., 'username: user').")
                    exit(1)
                username = credentials.get('username', username)
                password = credentials.get('password', password)

        self.connection = RouterOsApiPool(
                host = self.config_entry.hostname,
                username = username,
                password = password,
                port = self.config_entry.port,
                plaintext_login = True,
                ssl_context = None)

        self.connection.socket_timeout = config_handler.system_entry.socket_timeout
        self.api = None

    def _build_ssl_context(self):
        if not self.config_entry.use_ssl:
            return None

        ctx = ssl.create_default_context(
            cafile = self.config_entry.ssl_ca_file if self.config_entry.ssl_ca_file else None
        )
        if self.config_entry.no_ssl_certificate:
            ctx.check_hostname = False
            ctx.set_ciphers('ADH:@SECLEVEL=0')
        elif not self.config_entry.ssl_certificate_verify:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        else:
            ctx.check_hostname = self.config_entry.ssl_check_hostname
            ctx.verify_mode = ssl.CERT_REQUIRED

        return ctx

    def is_connected(self):
        if self.connection and self.connection.connected and self.api:
            return True
        return False

    def connect(self):
        connect_time = datetime.now()
        if self.is_connected() or self._in_connect_timeout(connect_time.timestamp()):
            return
        try:
            print(f'Connecting to router {self.router_name}@{self.config_entry.hostname}')
            if self.config_entry.use_ssl and self.config_entry.no_ssl_certificate:
                print(f'Warning: API_SSL connect without router SSL certificate is insecure and should not be used in production environments!')
            if self.config_entry.use_ssl:
                self.connection.ssl_context = self._build_ssl_context()
            self.connection.plaintext_login = self.config_entry.plaintext_login
            self.api = self.connection.get_api()
            self._set_connect_state(success = True, connect_time = connect_time)
        except (socket.error, socket.timeout, Exception) as exc:
            self._set_connect_state(success = False, connect_time = connect_time, exc = exc)
            raise RouterAPIConnectionError(f'Failed attemp to establish network connection to router: {self.router_name}@{self.config_entry.hostname}')

    def disconnect(self):
        if self.is_connected():
            self.connection.disconnect()
            self.api = None

    @check_connected
    def router_api(self):
        return self.api

    def _in_connect_timeout(self, connect_timestamp):
        connect_delay = self._connect_delay()
        if (connect_timestamp - self.last_failure_timestamp) < connect_delay:
            if config_handler.system_entry.verbose_mode:
                print(f'{self.router_name}@{self.config_entry.hostname}: in connect timeout, {int(connect_delay - (connect_timestamp - self.last_failure_timestamp))}secs remaining')
                print(f'Successive failure count: {self.successive_failure_count}')
            return True
        if config_handler.system_entry.verbose_mode:
            print(f'{self.router_name}@{self.config_entry.hostname}: OK to connect')
            if self.last_failure_timestamp > 0:
                print(f'Seconds since last failure: {connect_timestamp - self.last_failure_timestamp}')
                print(f'Prior successive failure count: {self.successive_failure_count}')
        return False

    def _connect_delay(self):
        mktxp_entry = config_handler.system_entry
        connect_delay = (1 + self.successive_failure_count / mktxp_entry.delay_inc_div) * mktxp_entry.initial_delay_on_failure
        return connect_delay if connect_delay < mktxp_entry.max_delay_on_failure else mktxp_entry.max_delay_on_failure


    def _set_connect_state(self, success = False, connect_time = datetime.now(), exc = None):
        if success:
            self.last_failure_timestamp = 0
            self.successive_failure_count = 0
            print(f'{connect_time.strftime("%Y-%m-%d %H:%M:%S")} Connection to router {self.router_name}@{self.config_entry.hostname} has been established')
        else:
            self.api = None
            self.successive_failure_count += 1
            self.last_failure_timestamp = connect_time.timestamp()
            print(f'{connect_time.strftime("%Y-%m-%d %H:%M:%S")} Connection to router {self.router_name}@{self.config_entry.hostname} has failed: {_sanitize_error_message(exc)}')
