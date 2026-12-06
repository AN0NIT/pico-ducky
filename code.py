# License : GPLv2.0
# copyright (c) 2023  Dave Bailey
# Author: Dave Bailey (dbisu, @daveisu)
# Pico and Pico W / Pico 2 W board support

import supervisor
import os
import pwmio
import time
import digitalio
from board import *
import board
from duckyinpython import *

IS_WIFI_BOARD = board.board_id in ("raspberry_pi_pico_w", "raspberry_pi_pico2_w")

if IS_WIFI_BOARD:
    import wifi
    from webapp import *

# sleep at the start to allow the device to be recognized by the host computer
time.sleep(0.5)


def startWiFi():
    try:
        from secrets import secrets
    except ImportError:
        print("WiFi secrets are kept in secrets.py, please add them there!")
        raise

    print("Starting WiFi AP")
    wifi.radio.enabled = True
    if wifi.radio.ap_active:
        try:
            wifi.radio.stop_ap()
        except Exception:
            pass
    wifi.radio.start_ap(secrets["ssid"], secrets["password"])

    host = str(wifi.radio.ipv4_address_ap)
    port = 80
    print(host, port)


# turn off automatically reloading when files are written to the pico
supervisor.runtime.autoreload = False

if board.board_id in ("raspberry_pi_pico", "raspberry_pi_pico2"):
    led = pwmio.PWMOut(board.LED, frequency=5000, duty_cycle=0)
elif IS_WIFI_BOARD:
    led = digitalio.DigitalInOut(board.LED)
    led.switch_to_output()
else:
    led = None

set_led_device(led)


async def run_payload_on_startup():
    try:
        progStatus = getProgrammingStatus()
        print("progStatus", progStatus)
        if not progStatus:
            print("Finding payload")
            if "loot.bin" in os.listdir("/"):
                print("loot.bin exists, skipping payload execution.")
            else:
                payload = selectPayload()
                await asyncio.sleep(0.1)
                print("Running", payload)
                await runScript(payload)
        else:
            print("Setup mode active, skipping startup payload")
    except Exception as e:
        print("Startup payload error:", e)


led_state = False


async def main_loop():
    global led, button1

    button_task = asyncio.create_task(monitor_buttons(button1))
    payload_task = asyncio.create_task(run_payload_on_startup())
    queue_task = asyncio.create_task(process_script_queue())
    led_task = asyncio.create_task(monitor_led_changes())

    if IS_WIFI_BOARD:
        pico_led_task = asyncio.create_task(blink_pico_w_led(led))
        print("Starting Wifi")
        startWiFi()
        print("Starting Web Service")
        webservice_task = asyncio.create_task(startWebService())
        await asyncio.gather(
            pico_led_task,
            button_task,
            queue_task,
            webservice_task,
            payload_task,
            led_task,
        )
    else:
        pico_led_task = asyncio.create_task(blink_pico_led(led))
        await asyncio.gather(
            pico_led_task,
            button_task,
            queue_task,
            payload_task,
            led_task,
        )


asyncio.run(main_loop())
