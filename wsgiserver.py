# SPDX-FileCopyrightText: Copyright (c) 2019 Matt Costi for Adafruit Industries
#
# SPDX-License-Identifier: MIT

"""
`wsgiserver`
================================================================================

A simple WSGI (Web Server Gateway Interface) server for CircuitPython native WiFi.
Hardened against stalled clients, empty preconnect sockets, keep-alive hangs,
socket leaks, and non-blocking EAGAIN busy-loops that starve CYW43 WiFi on
Raspberry Pi Pico W / Pico 2 W.
"""
# pylint: disable=no-name-in-module

import io
import gc
import time
import errno
from micropython import const
import socketpool
import wifi

class BadRequestError(Exception):
    """Raised when the client sends a malformed or empty HTTP request."""
    pass


_BUFFER_SIZE = const(256)
_MAX_LINE_BYTES = const(4096)
_MAX_HEADERS = const(48)
_MAX_BODY_BYTES = const(65536)
_SOCKET_TIMEOUT_S = 2.0
_EAGAIN_DELAY_S = 0.005

_EAGAIN = getattr(errno, "EAGAIN", 11)
_ETIMEDOUT = getattr(errno, "ETIMEDOUT", 110)
_ECONNRESET = getattr(errno, "ECONNRESET", 104)

_TRANSIENT_ERRNOS = (
    _EAGAIN,
    getattr(errno, "EWOULDBLOCK", _EAGAIN),
)

_DISCONNECT_ERRNOS = (
    _ECONNRESET,
    getattr(errno, "EPIPE", 32),
    getattr(errno, "ENOTCONN", 128),
    getattr(errno, "EBADF", 9),
    _ETIMEDOUT,
    116,  # lwIP ETIMEDOUT
    getattr(errno, "ECONNABORTED", 103),
    getattr(errno, "EHOSTUNREACH", 113),
)

_read_buf = bytearray(_BUFFER_SIZE)


def _readline(socketin, deadline):
    """Read a CRLF-terminated HTTP line as bytes without UTF-8 decoding per byte."""
    data = bytearray()
    while True:
        if time.monotonic() > deadline:
            raise OSError(_ETIMEDOUT, "Request line timeout")
        if len(data) >= _MAX_LINE_BYTES:
            raise BadRequestError("Request line too long")
        try:
            num = socketin.recv_into(_read_buf, 1)
            if num == 0:
                return bytes(data)
            data.append(_read_buf[0])
            if data[-1] == 10:  # '\n'
                if len(data) >= 2 and data[-2] == 13:  # '\r\n'
                    return bytes(data[:-2])
                return bytes(data[:-1])
        except OSError as ex:
            if ex.errno in _TRANSIENT_ERRNOS:
                time.sleep(_EAGAIN_DELAY_S)
                continue
            raise


def _read_exact(socketin, length, deadline):
    """Read exactly `length` bytes (bounded) from the socket."""
    if length <= 0:
        return b""
    if length > _MAX_BODY_BYTES:
        raise BadRequestError("Payload too large")

    chunks = []
    total = 0
    while total < length:
        if time.monotonic() > deadline:
            raise OSError(_ETIMEDOUT, "Request body timeout")
        remaining = length - total
        to_read = _BUFFER_SIZE if remaining > _BUFFER_SIZE else remaining
        try:
            num = socketin.recv_into(_read_buf, to_read)
            if num == 0:
                break
            chunks.append(bytes(_read_buf[:num]))
            total += num
        except OSError as ex:
            if ex.errno in _TRANSIENT_ERRNOS:
                time.sleep(_EAGAIN_DELAY_S)
                continue
            raise
    return b"".join(chunks)


def parse_headers(sock, deadline=None):
    """Parse HTTP headers until the blank terminator line."""
    if deadline is None:
        deadline = time.monotonic() + _SOCKET_TIMEOUT_S

    headers = {}
    count = 0
    while count < _MAX_HEADERS:
        raw_line = _readline(sock, deadline)
        if not raw_line:
            break
        count += 1
        line = raw_line.decode("utf-8", "replace")
        if ":" not in line:
            raise BadRequestError("Malformed header")
        title, content = line.split(":", 1)
        headers[title.strip().lower()] = content.strip()
    return headers


class WSGIServer:
    """A simple, fault-tolerant server implementing the WSGI interface."""

    def __init__(self, port=80, debug=False, application=None):
        self.application = application
        self.port = port
        self._pool = None
        self._server_sock = None
        self._client_sock = None
        self._debug = debug

        self._response_status = None
        self._response_headers = []

    def _close_client(self):
        if self._client_sock is not None:
            try:
                self._client_sock.close()
            except OSError:
                pass
            self._client_sock = None

    def stop(self):
        """Close client and server sockets cleanly."""
        self._close_client()
        if self._server_sock is not None:
            try:
                self._server_sock.close()
            except OSError:
                pass
            self._server_sock = None

    def start(self):
        """Bind and listen for incoming HTTP connections."""
        self.stop()
        if self._pool is None:
            self._pool = socketpool.SocketPool(wifi.radio)

        self._server_sock = self._pool.socket(self._pool.AF_INET, self._pool.SOCK_STREAM)
        try:
            self._server_sock.setsockopt(self._pool.SOL_SOCKET, self._pool.SO_REUSEADDR, 1)
        except Exception:
            pass

        host = str(wifi.radio.ipv4_address_ap)
        self._server_sock.bind((host, self.port))
        self._server_sock.listen(4)
        self._server_sock.setblocking(False)

    def pretty_ip(self):
        return f"http://{wifi.radio.ipv4_address_ap}:{self.port}"

    def update_poll(self):
        """Poll for one client request, handle it safely, and always close the socket.
        Returns True if a client connection was processed, False if idle.
        """
        if not self._server_sock:
            return False

        self.client_available()
        if not self._client_sock:
            return False

        try:
            try:
                self._client_sock.settimeout(_SOCKET_TIMEOUT_S)
            except Exception:
                pass

            environ = self._get_environ(self._client_sock)
            if environ is None:
                # Client closed connection cleanly before sending bytes (e.g. preconnect)
                return True

            result = self.application(environ, self._start_response)
            self.finish_response(result)
        except BadRequestError:
            try:
                self._start_response("400 Bad Request", [("Content-Type", "text/plain")])
                self.finish_response([b"400 Bad Request"])
            except OSError:
                pass
        except OSError as ex:
            if ex.errno not in _DISCONNECT_ERRNOS and self._debug:
                print("WSGI socket error:", ex)
        except Exception as ex:
            print("WSGI app error:", ex)
            try:
                self._start_response("500 Internal Server Error", [("Content-Type", "text/plain")])
                self.finish_response([b"500 Internal Server Error"])
            except Exception:
                pass
        finally:
            self._close_client()
            gc.collect()
        return True

    def finish_response(self, result):
        """Send HTTP status, headers, and response body with explicit Content-Length."""
        if not self._client_sock:
            return

        status = self._response_status or "200 OK"
        chunks = []
        total_len = 0
        for data in result:
            if isinstance(data, str):
                data = data.encode("utf-8")
            elif not isinstance(data, (bytes, bytearray)):
                data = str(data).encode("utf-8")
            if data:
                chunks.append(data)
                total_len += len(data)

        has_content_len = False
        has_connection = False
        header_lines = ["HTTP/1.1 {0}\r\n".format(status)]
        for name, val in self._response_headers:
            lname = name.lower()
            if lname == "content-length":
                has_content_len = True
            elif lname == "connection":
                has_connection = True
            header_lines.append("{0}: {1}\r\n".format(name, val))

        if not has_content_len:
            header_lines.append("Content-Length: {0}\r\n".format(total_len))
        if not has_connection:
            header_lines.append("Connection: close\r\n")
        header_lines.append("\r\n")

        self._send_all("".join(header_lines).encode("utf-8"))
        for chunk in chunks:
            self._send_all(chunk)

    def _send_all(self, data):
        """Send all bytes in `data` with bounded timeout on EAGAIN."""
        deadline = time.monotonic() + _SOCKET_TIMEOUT_S
        bytes_sent = 0
        total = len(data)
        while bytes_sent < total:
            if time.monotonic() > deadline:
                raise OSError(_ETIMEDOUT, "Send timeout")
            try:
                sent = self._client_sock.send(data[bytes_sent:])
                if sent == 0:
                    raise OSError(_ECONNRESET, "Socket closed during send")
                bytes_sent += sent
            except OSError as ex:
                if ex.errno in _TRANSIENT_ERRNOS:
                    time.sleep(_EAGAIN_DELAY_S)
                    continue
                raise

    def client_available(self):
        """Accept a pending client connection if one is available."""
        if not self._server_sock:
            return None
        if self._client_sock is None:
            try:
                self._client_sock, _ = self._server_sock.accept()
            except OSError as ex:
                if ex.errno in _TRANSIENT_ERRNOS:
                    return None
                # Server socket itself broke (e.g. WiFi reset); restart it
                print("Accept error, restarting server socket:", ex)
                self.start()
        return self._client_sock

    def _start_response(self, status, response_headers):
        self._response_status = status
        self._response_headers = [("Server", "PicoDuckyWSGI")] + list(response_headers)

    def _get_environ(self, client):
        """Parse request line, headers, and optional Content-Length body into WSGI environ."""
        deadline = time.monotonic() + _SOCKET_TIMEOUT_S
        raw_line = _readline(client, deadline)
        if not raw_line:
            return None

        line = raw_line.decode("utf-8", "replace")
        try:
            method, path, ver = line.rstrip("\r\n").split(None, 2)
        except ValueError:
            raise BadRequestError("Unknown request from client.")

        env = {
            "wsgi.version": (1, 0),
            "wsgi.url_scheme": "http",
            "wsgi.multithread": False,
            "wsgi.multiprocess": False,
            "wsgi.run_once": False,
            "REQUEST_METHOD": method.upper(),
            "SCRIPT_NAME": "",
            "SERVER_NAME": str(wifi.radio.ipv4_address_ap),
            "SERVER_PROTOCOL": ver,
            "SERVER_PORT": self.port,
        }

        if "?" in path:
            env["PATH_INFO"], env["QUERY_STRING"] = path.split("?", 1)
        else:
            env["PATH_INFO"] = path
            env["QUERY_STRING"] = ""

        headers = parse_headers(client, deadline)
        if "content-type" in headers:
            env["CONTENT_TYPE"] = headers["content-type"]

        content_length = 0
        if "content-length" in headers:
            env["CONTENT_LENGTH"] = headers["content-length"]
            try:
                content_length = int(headers["content-length"])
            except ValueError:
                raise BadRequestError("Invalid Content-Length")

        if content_length > 0:
            body = _read_exact(client, content_length, deadline)
            env["wsgi.input"] = io.StringIO(body.decode("utf-8", "replace"))
        else:
            env["wsgi.input"] = io.StringIO("")

        for name, value in headers.items():
            key = "HTTP_" + name.replace("-", "_").upper()
            if key in env:
                value = "{0},{1}".format(env[key], value)
            env[key] = value

        return env
