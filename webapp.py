# License : GPLv2.0
# copyright (c) 2023  Dave Bailey
# Author: Dave Bailey (dbisu, @daveisu)
# Pico W / Pico 2 W Web Interface

import gc
import os
import storage
import asyncio
import board
import wifi

import wsgiserver as server
from adafruit_wsgi.wsgi_app import WSGIApp

from duckyinpython import (
    get_active_payload_info,
    get_runner_status,
    list_payload_files,
    queue_script,
    resolve_payload_path,
    set_saved_payload,
)

_BASE_CSS = """
*{box-sizing:border-box}
body{margin:0;padding:16px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#0f172a;color:#e2e8f0;line-height:1.45}
.wrap{max-width:860px;margin:0 auto}
header{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;margin-bottom:16px;padding-bottom:12px;border-bottom:1px solid #1e293b}
h1{margin:0;font-size:1.35rem;color:#f8fafc}
.sub{font-size:0.82rem;color:#94a3b8}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px;margin-bottom:16px}
.card{background:#1e293b;border:1px solid #334155;border-radius:10px;padding:12px 14px}
.lbl{font-size:0.72rem;text-transform:uppercase;letter-spacing:.05em;color:#94a3b8;margin-bottom:4px}
.val{font-size:0.95rem;font-weight:600;color:#f1f5f9;word-break:break-word}
.badge{display:inline-block;padding:2px 8px;border-radius:999px;font-size:0.72rem;font-weight:600}
.b-ok{background:#064e3b;color:#6ee7b7}
.b-warn{background:#78350f;color:#fcd34d}
.b-pin{background:#312e81;color:#c7d2fe}
.b-run{background:#1e3a8a;color:#93c5fd}
.banner{padding:10px 14px;border-radius:8px;margin-bottom:14px;font-size:0.9rem;border:1px solid #334155;background:#1e293b}
.banner.ok{border-color:#059669;background:#064e3b;color:#d1fae5}
.banner.err{border-color:#dc2626;background:#450a0a;color:#fecaca}
table{width:100%;border-collapse:collapse;background:#1e293b;border:1px solid #334155;border-radius:10px;overflow:hidden;margin-bottom:16px}
th,td{text-align:left;padding:10px 12px;border-bottom:1px solid #334155;font-size:0.9rem}
th{background:#0f172a;color:#94a3b8;font-size:0.75rem;text-transform:uppercase;letter-spacing:.04em}
tr:last-child td{border-bottom:none}
.acts{display:flex;flex-wrap:wrap;gap:6px}
.btn,button,input[type=submit]{display:inline-block;padding:6px 11px;border-radius:6px;border:1px solid #475569;background:#334155;color:#f8fafc;text-decoration:none;font-size:0.82rem;font-weight:500;cursor:pointer}
.btn:hover,button:hover,input[type=submit]:hover{background:#475569}
.btn-p{background:#2563eb;border-color:#3b82f6;color:#fff}
.btn-p:hover{background:#1d4ed8}
.btn-g{background:#059669;border-color:#10b981;color:#fff}
.btn-g:hover{background:#047857}
.btn-d{background:#991b1b;border-color:#dc2626;color:#fecaca}
.btn-d:hover{background:#7f1d1d}
input[type=text],textarea{width:100%;background:#0f172a;color:#f8fafc;border:1px solid #334155;border-radius:8px;padding:10px;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:0.9rem}
textarea{min-height:48vh;resize:vertical;line-height:1.4}
.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px}
details{background:#1e293b;border:1px solid #334155;border-radius:10px;padding:10px 14px;font-size:0.84rem;color:#cbd5e1}
summary{cursor:pointer;font-weight:600;color:#94a3b8}
code{background:#0f172a;padding:1px 5px;border-radius:4px;font-size:0.82rem}
"""

_PAGE_WRAP = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>{css}</style>
</head>
<body>
<div class="wrap">
{body}
</div>
</body>
</html>"""


def _html_escape(text):
    if not isinstance(text, str):
        text = str(text)
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def _render_page(title, body):
    return _PAGE_WRAP.format(title=_html_escape(title), css=_BASE_CSS, body=body)


def setPayload(payload_number):
    if payload_number == 1:
        return "payload.dd"
    return "payload" + str(payload_number) + ".dd"


_HEX_DIGITS = "0123456789ABCDEFabcdef"


def _unquote_percent(value):
    """Percent-decode %XX sequences without altering '+' (for URL path segments)."""
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", "replace")
    if "%" not in value:
        return value

    raw = value.encode("utf-8")
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        if raw[i] == 37 and i + 2 < n:  # '%'
            h1 = chr(raw[i + 1])
            h2 = chr(raw[i + 2])
            if h1 in _HEX_DIGITS and h2 in _HEX_DIGITS:
                out.append(int(h1 + h2, 16))
                i += 3
                continue
        out.append(raw[i])
        i += 1
    return out.decode("utf-8", "replace")


def cleanup_text(value):
    """Decode application/x-www-form-urlencoded text safely to str."""
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", "replace")
    # In x-www-form-urlencoded, '+' represents space BEFORE %XX decoding (%2B -> '+').
    return _unquote_percent(value.replace("+", " "))


def _parse_form(request):
    raw = request.body.getvalue()
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", "replace")
    form_data = {}
    if not raw:
        return form_data
    for field in raw.split("&"):
        if not field:
            continue
        if "=" in field:
            k, v = field.split("=", 1)
        else:
            k, v = field, ""
        form_data[cleanup_text(k)] = cleanup_text(v)
    return form_data


def _sanitize_payload_name(raw_name, ensure_ext=False, is_form=False):
    """Sanitize payload filename to prevent path traversal or touching system files."""
    decoded = cleanup_text(raw_name) if is_form else _unquote_percent(raw_name)
    name = decoded.strip()
    if not name or "/" in name or "\\" in name or ".." in name:
        return None
    if ensure_ext and ".dd" not in name.lower():
        name = name + ".dd"
    if ".dd" not in name.lower() or name.lower().endswith(".tmp"):
        return None
    return name


def _is_storage_readonly():
    try:
        return storage.getmount("/").readonly
    except Exception:
        return False


def _write_payload_file(filename, textbuffer):
    """Safely normalize newlines and write payload using a temp file swap."""
    clean_name = _sanitize_payload_name(filename, ensure_ext=False)
    if not clean_name:
        return (False, "Invalid payload filename (must include .dd and no path separators).")

    normalized = textbuffer.replace("\r\n", "\n").replace("\r", "\n")
    if normalized and not normalized.endswith("\n"):
        normalized += "\n"

    tmp_name = clean_name + ".tmp"
    changed_ro = False
    try:
        mnt = storage.getmount("/")
        if mnt.readonly:
            storage.remount("/", readonly=False)
            changed_ro = True

        with open(tmp_name, "w", encoding="utf-8") as f:
            f.write(normalized)
            f.flush()

        # Verify existing file can be replaced cleanly on FATFS
        try:
            os.remove(clean_name)
        except OSError:
            pass
        os.rename(tmp_name, clean_name)
        return (True, clean_name)
    except RuntimeError:
        return (
            False,
            "Filesystem is read-only because USB mass storage is active. "
            "Disable USB drive mode (GP15) to write scripts via WiFi.",
        )
    except OSError as e:
        try:
            os.remove(tmp_name)
        except OSError:
            pass
        return (False, "Write failed: " + str(e))
    finally:
        if changed_ro:
            try:
                storage.remount("/", readonly=True)
            except Exception:
                pass


def _delete_payload_file(filename):
    clean_name = _sanitize_payload_name(filename, ensure_ext=False)
    if not clean_name:
        return (False, "Invalid payload filename.")

    changed_ro = False
    try:
        mnt = storage.getmount("/")
        if mnt.readonly:
            storage.remount("/", readonly=False)
            changed_ro = True
        os.remove(clean_name)
        return (True, clean_name)
    except RuntimeError:
        return (
            False,
            "Filesystem is read-only because USB mass storage is active. "
            "Disable USB drive mode (GP15) to delete scripts via WiFi.",
        )
    except OSError as e:
        return (False, "Delete failed: " + str(e))
    finally:
        if changed_ro:
            try:
                storage.remount("/", readonly=True)
            except Exception:
                pass


def _file_size_str(filename):
    try:
        return f"{os.stat(filename)[6]} B"
    except OSError:
        return "-"


def ducky_main(request, message=None, is_error=False):
    active_info = get_active_payload_info()
    active_name = active_info["payload"]
    active_src = active_info["source"]
    active_pin = active_info["pin"]
    runner = get_runner_status()
    ro = _is_storage_readonly()
    ap_ip = str(wifi.radio.ipv4_address_ap)

    if active_src == "pin":
        active_desc = f"{_html_escape(active_name)} <span class='badge b-pin'>Pin {active_pin}</span>"
    elif active_src == "saved":
        active_desc = f"{_html_escape(active_name)} <span class='badge b-ok'>Selected</span>"
    else:
        active_desc = f"{_html_escape(active_name)} <span class='badge b-ok'>Default</span>"

    if runner["running"]:
        run_desc = f"<span class='badge b-run'>Running: {_html_escape(runner['current'])}</span>"
    else:
        run_desc = "<span class='badge b-ok'>Idle</span>"
        if runner["last_error"]:
            run_desc += f" <span class='sub'>(Last error: {_html_escape(runner['last_error'])})</span>"

    stor_desc = (
        "<span class='badge b-warn'>Read-Only (USB Drive Active)</span>"
        if ro
        else "<span class='badge b-ok'>Writable</span>"
    )

    banner_html = ""
    if message:
        cls = "err" if is_error else "ok"
        banner_html = f"<div class='banner {cls}'>{_html_escape(message)}</div>"

    rows = []
    for fname in list_payload_files():
        ef = _html_escape(fname)
        is_act = fname == active_name
        badge = ""
        if is_act:
            badge = (
                f" <span class='badge b-pin'>Pin {active_pin}</span>"
                if active_src == "pin"
                else " <span class='badge b-ok'>Active</span>"
            )
        set_btn = ""
        if active_src != "pin" and not is_act:
            set_btn = f"<a class='btn' href='/select/{ef}'>Set Active</a>"

        rows.append(
            f"<tr>"
            f"<td><strong>{ef}</strong>{badge}</td>"
            f"<td>{_file_size_str(fname)}</td>"
            f"<td class='acts'>"
            f"<a class='btn btn-g' href='/run/{ef}'>Run</a>"
            f"{set_btn}"
            f"<a class='btn' href='/edit/{ef}'>Edit</a>"
            f"<a class='btn btn-d' href='/delete/{ef}' onclick=\"return confirm('Delete {ef}?');\">Delete</a>"
            f"</td></tr>"
        )

    if not rows:
        rows.append("<tr><td colspan='3'>No payload files found. Create one below.</td></tr>")

    body = f"""
    <header>
      <div>
        <h1>Pico Ducky Control</h1>
        <div class="sub">Board: {_html_escape(board.board_id)} &bull; AP: http://{_html_escape(ap_ip)}</div>
      </div>
      <div class="acts">
        <a class="btn" href="/ducky">Refresh</a>
        <a class="btn btn-p" href="/new">+ New Script</a>
      </div>
    </header>
    {banner_html}
    <div class="grid">
      <div class="card"><div class="lbl">Startup / Button Payload</div><div class="val">{active_desc}</div></div>
      <div class="card"><div class="lbl">Execution Engine</div><div class="val">{run_desc}</div></div>
      <div class="card"><div class="lbl">Flash Storage</div><div class="val">{stor_desc}</div></div>
    </div>
    <table>
      <thead><tr><th>Payload</th><th>Size</th><th>Actions</th></tr></thead>
      <tbody>{"".join(rows)}</tbody>
    </table>
    <details>
      <summary>Hardware Pinout Reference</summary>
      <p>
        <code>GP0</code> &rarr; GND: Setup Mode (skip startup payload) &bull;
        <code>GP15</code> &rarr; GND: Toggle USB Drive visibility &bull;
        <code>GP22</code> &rarr; GND: Run active payload button
      </p>
      <p>
        Hardware Payload Overrides:
        <code>GP4</code> = payload.dd,
        <code>GP5</code> = payload2.dd,
        <code>GP10</code> = payload3.dd,
        <code>GP11</code> = payload4.dd
      </p>
    </details>
    """
    return _render_page("Pico Ducky Control", body)


def _render_status(title, message, is_error=False, extra_links=""):
    cls = "err" if is_error else "ok"
    body = f"""
    <header>
      <h1>Pico Ducky Control</h1>
      <a class="btn" href="/ducky">Home</a>
    </header>
    <div class="banner {cls}">{_html_escape(message)}</div>
    <div class="acts">
      <a class="btn btn-p" href="/ducky">Back to Dashboard</a>
      {extra_links}
    </div>
    """
    return _render_page(title, body)


web_app = WSGIApp()


@web_app.route("/")
def index(request):
    return ("200 OK", [("Content-Type", "text/html; charset=utf-8")], ducky_main(request))


@web_app.route("/ducky")
def duck_main(request):
    return ("200 OK", [("Content-Type", "text/html; charset=utf-8")], ducky_main(request))


@web_app.route("/favicon.ico")
def favicon(request):
    return ("204 No Content", [], "")


@web_app.route("/edit/<filename>")
def edit(request, filename):
    clean = _sanitize_payload_name(filename, ensure_ext=False)
    resolved = resolve_payload_path(clean) if clean else None
    if not resolved:
        return (
            "404 Not Found",
            [("Content-Type", "text/html; charset=utf-8")],
            _render_status("Not Found", f"Payload not found: {filename}", is_error=True),
        )

    try:
        with open(resolved, "r", encoding="utf-8") as f:
            textbuffer = f.read()
    except OSError as e:
        return (
            "500 Internal Server Error",
            [("Content-Type", "text/html; charset=utf-8")],
            _render_status("Read Error", f"Unable to open {resolved}: {e}", is_error=True),
        )

    ef = _html_escape(resolved)
    body = f"""
    <header>
      <div>
        <h1>Edit Script: {ef}</h1>
        <div class="sub" id="meta"></div>
      </div>
      <a class="btn" href="/ducky">Back</a>
    </header>
    <form action="/write/{ef}" method="POST">
      <textarea id="ed" name="scriptData" spellcheck="false" autocapitalize="off" autocomplete="off">{_html_escape(textbuffer)}</textarea>
      <div class="row">
        <button class="btn btn-p" type="submit" name="after" value="save">Save</button>
        <button class="btn btn-g" type="submit" name="after" value="run">Save &amp; Run</button>
        <a class="btn" href="/ducky">Cancel</a>
      </div>
    </form>
    <script>
    (function(){{var t=document.getElementById('ed'),m=document.getElementById('meta');
    function u(){{m.textContent=t.value.split('\\n').length+' lines, '+t.value.length+' chars';}}
    t.addEventListener('input',u);u();}})();
    </script>
    """
    return ("200 OK", [("Content-Type", "text/html; charset=utf-8")], _render_page("Edit " + resolved, body))


@web_app.route("/write/<filename>", methods=["POST"])
def write_script(request, filename):
    form_data = _parse_form(request)
    textbuffer = form_data.get("scriptData", "")
    ok, result = _write_payload_file(filename, textbuffer)
    if not ok:
        return (
            "409 Conflict",
            [("Content-Type", "text/html; charset=utf-8")],
            _render_status("Save Failed", result, is_error=True),
        )

    if form_data.get("after") == "run":
        qok, qres = queue_script(result)
        msg = f"Saved {result} and queued for execution." if qok else f"Saved {result}, but run failed: {qres}"
        return (
            "200 OK",
            [("Content-Type", "text/html; charset=utf-8")],
            ducky_main(request, message=msg, is_error=not qok),
        )

    return (
        "200 OK",
        [("Content-Type", "text/html; charset=utf-8")],
        ducky_main(request, message=f"Saved script: {result}"),
    )


@web_app.route("/new", methods=["GET", "POST"])
def write_new_script(request):
    if request.method == "GET":
        body = """
        <header>
          <div>
            <h1>New DuckyScript</h1>
            <div class="sub">Extension <code>.dd</code> is added automatically if omitted</div>
          </div>
          <a class="btn" href="/ducky">Back</a>
        </header>
        <form action="/new" method="POST">
          <div class="lbl">Script Filename</div>
          <input type="text" name="scriptName" placeholder="e.g. payload2.dd" required autocomplete="off">
          <div class="lbl" style="margin-top:12px">DuckyScript Content</div>
          <textarea name="scriptData" placeholder="REM Enter DuckyScript commands here..." spellcheck="false" autocapitalize="off" autocomplete="off"></textarea>
          <div class="row">
            <button class="btn btn-p" type="submit" name="after" value="save">Create Script</button>
            <button class="btn btn-g" type="submit" name="after" value="run">Create &amp; Run</button>
            <a class="btn" href="/ducky">Cancel</a>
          </div>
        </form>
        """
        return ("200 OK", [("Content-Type", "text/html; charset=utf-8")], _render_page("New Script", body))

    form_data = _parse_form(request)
    filename = _sanitize_payload_name(form_data.get("scriptName", ""), ensure_ext=True, is_form=True)
    if not filename:
        return (
            "400 Bad Request",
            [("Content-Type", "text/html; charset=utf-8")],
            _render_status("Invalid Name", "Please provide a valid filename without slashes or '..'.", is_error=True),
        )

    ok, result = _write_payload_file(filename, form_data.get("scriptData", ""))
    if not ok:
        return (
            "409 Conflict",
            [("Content-Type", "text/html; charset=utf-8")],
            _render_status("Save Failed", result, is_error=True),
        )

    if form_data.get("after") == "run":
        qok, qres = queue_script(result)
        msg = f"Created {result} and queued for execution." if qok else f"Created {result}, but run failed: {qres}"
        return (
            "200 OK",
            [("Content-Type", "text/html; charset=utf-8")],
            ducky_main(request, message=msg, is_error=not qok),
        )

    return (
        "200 OK",
        [("Content-Type", "text/html; charset=utf-8")],
        ducky_main(request, message=f"Created script: {result}"),
    )


@web_app.route("/delete/<filename>")
def delete(request, filename):
    ok, result = _delete_payload_file(filename)
    if not ok:
        return (
            "409 Conflict",
            [("Content-Type", "text/html; charset=utf-8")],
            ducky_main(request, message=result, is_error=True),
        )
    return (
        "200 OK",
        [("Content-Type", "text/html; charset=utf-8")],
        ducky_main(request, message=f"Deleted script: {result}"),
    )


@web_app.route("/select/<filename>")
def select_active(request, filename):
    clean = _sanitize_payload_name(filename, ensure_ext=False)
    if not clean:
        return (
            "400 Bad Request",
            [("Content-Type", "text/html; charset=utf-8")],
            ducky_main(request, message="Invalid payload filename.", is_error=True),
        )
    ok, result = set_saved_payload(clean)
    if not ok:
        return (
            "409 Conflict",
            [("Content-Type", "text/html; charset=utf-8")],
            ducky_main(request, message=result, is_error=True),
        )
    return (
        "200 OK",
        [("Content-Type", "text/html; charset=utf-8")],
        ducky_main(request, message=f"Active startup/button payload set to: {result}"),
    )


@web_app.route("/run/<filename>")
def run_script_route(request, filename):
    clean = _sanitize_payload_name(filename, ensure_ext=False)
    if not clean:
        return (
            "400 Bad Request",
            [("Content-Type", "text/html; charset=utf-8")],
            ducky_main(request, message="Invalid payload filename.", is_error=True),
        )
    ok, result = queue_script(clean)
    if not ok:
        return (
            "404 Not Found",
            [("Content-Type", "text/html; charset=utf-8")],
            ducky_main(request, message=result, is_error=True),
        )
    return (
        "200 OK",
        [("Content-Type", "text/html; charset=utf-8")],
        ducky_main(request, message=f"Queued script for execution: {result}"),
    )


@web_app.route("/api/run/<filenumber>")
def run_script_api(request, filenumber):
    try:
        num = int(filenumber)
    except ValueError:
        return ("400 Bad Request", [("Content-Type", "text/plain")], "Invalid payload number")

    filename = setPayload(num)
    ok, result = queue_script(filename)
    if not ok:
        return (
            "404 Not Found",
            [("Content-Type", "text/html; charset=utf-8")],
            _render_status("Payload Not Found", result, is_error=True),
        )
    return (
        "200 OK",
        [("Content-Type", "text/html; charset=utf-8")],
        _render_status("Payload Queued", f"Queued script for execution: {result}"),
    )


def _ensure_ap_active():
    """Verify WiFi AP is still active; restart it cleanly if it dropped."""
    if wifi.radio.ap_active:
        return True
    try:
        from secrets import secrets
        print("WiFi AP dropped; restarting AP...")
        wifi.radio.enabled = True
        wifi.radio.start_ap(secrets["ssid"], secrets["password"])
        return wifi.radio.ap_active
    except Exception as e:
        print("Failed to restart WiFi AP:", e)
        return False


async def startWebService():
    host = str(wifi.radio.ipv4_address_ap)
    port = 80
    print(host, port)

    wsgiServer = server.WSGIServer(port, application=web_app)
    print(f"open this IP in your browser: http://{host}:{port}/")
    wsgiServer.start()

    ap_check_counter = 0
    while True:
        served = False
        try:
            ap_check_counter += 1
            if ap_check_counter >= 200:  # ~2s when idle
                ap_check_counter = 0
                if not wifi.radio.ap_active:
                    if _ensure_ap_active():
                        wsgiServer.start()

            served = wsgiServer.update_poll()
        except Exception as e:
            print("WebService loop error, restarting server:", e)
            try:
                wsgiServer.start()
            except Exception as restart_err:
                print("Server restart failed:", restart_err)
                await asyncio.sleep(0.5)
            gc.collect()

        await asyncio.sleep(0 if served else 0.01)
