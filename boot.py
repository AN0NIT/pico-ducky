# License : GPLv2.0
# copyright (c) 2023  Dave Bailey
# Author: Dave Bailey (dbisu, @daveisu)
# Pico and Pico W / Pico 2 W board support

from board import *
import board
import digitalio
import storage
import os


def _resolve_boot_payload():
    """Determine startup payload in boot.py without leaving payload pins allocated."""
    files = os.listdir()
    pin_map = (
        (GP4, "payload.dd"),
        (GP5, "payload2.dd"),
        (GP10, "payload3.dd"),
        (GP11, "payload4.dd"),
    )
    for gpio, name in pin_map:
        pin = digitalio.DigitalInOut(gpio)
        try:
            pin.switch_to_input(pull=digitalio.Pull.UP)
            if not pin.value:
                if name in files:
                    return name
                if (name + ".txt") in files:
                    return name + ".txt"
                return name
        finally:
            pin.deinit()

    if "active_payload.cfg" in files:
        try:
            with open("active_payload.cfg", "r") as f:
                saved = f.read().strip()
            if saved in files:
                return saved
        except OSError:
            pass

    if "payload.dd" in files:
        return "payload.dd"
    if "payload.dd.txt" in files:
        return "payload.dd.txt"
    return "payload.dd"


def is_exfil_enabled(payload_path=None):
    if payload_path is None:
        payload_path = _resolve_boot_payload()
    try:
        with open(payload_path, "r") as f:
            for line in f:
                if "$_EXFIL_MODE_ENABLED" in line and "TRUE" in line.upper():
                    return True
    except OSError:
        pass
    return False


exfil_enabled = is_exfil_enabled()
loot_exists = "loot.bin" in os.listdir()
noStorage = False
noStoragePin = digitalio.DigitalInOut(GP15)
noStoragePin.switch_to_input(pull=digitalio.Pull.UP)
noStorageStatus = noStoragePin.value

# If GP15 is not connected, it will default to being pulled high (True)
# If GP15 is connected to GND, it will be low (False)
#
# Pico:
#   GP15 not connected == USB visible
#   GP15 connected to GND == USB not visible
#
# Pico W / Pico 2 W:
#   GP15 not connected == USB NOT visible
#   GP15 connected to GND == USB visible
if exfil_enabled and not loot_exists:
    storage.disable_usb_drive()

if board.board_id in ("raspberry_pi_pico", "raspberry_pi_pico2"):
    noStorage = not noStorageStatus
elif board.board_id in ("raspberry_pi_pico_w", "raspberry_pi_pico2_w"):
    noStorage = noStorageStatus

if noStorage:
    storage.disable_usb_drive()
    print("Disabling USB drive")
else:
    print("USB drive enabled")
