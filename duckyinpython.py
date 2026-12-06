# License : GPLv2.0
# copyright (c) 2026  Dave Bailey
# Author: Dave Bailey (dbisu, @daveisu)
#
#  TODO: ADD support for the following:
# Add jitter
# Add LED functionality
import os
import re
import time
import random
import storage
import digitalio
from digitalio import DigitalInOut, Pull
from adafruit_debouncer import Debouncer
import board
from board import *
import asyncio
import usb_hid
from adafruit_hid.keyboard import Keyboard
from adafruit_hid.consumer_control import ConsumerControl
from adafruit_hid.consumer_control_code import ConsumerControlCode
from pins import *

# comment out these lines for non_US keyboards
from adafruit_hid.keyboard_layout_us import KeyboardLayoutUS as KeyboardLayout
from adafruit_hid.keycode import Keycode

# uncomment these lines for non_US keyboards
# replace LANG with appropriate language
#from keyboard_layout_win_LANG import KeyboardLayout as KeyboardLayout
#from keycode_win_LANG import Keycode

ACTIVE_PAYLOAD_FILE = "active_payload.cfg"
_led_device = None

def set_led_device(led_obj):
    global _led_device
    _led_device = led_obj

def _set_led_state(value):
    if _led_device is None:
        return
    try:
        if hasattr(_led_device, "duty_cycle"):
            _led_device.duty_cycle = 65535 if value else 0
        else:
            _led_device.value = bool(value)
    except Exception:
        pass

def _toggle_led_state():
    if _led_device is None:
        return
    try:
        if hasattr(_led_device, "duty_cycle"):
            _led_device.duty_cycle = 0 if _led_device.duty_cycle > 0 else 65535
        else:
            _led_device.value = not _led_device.value
    except Exception:
        pass

def _capsOn():
    return kbd.led_on(Keyboard.LED_CAPS_LOCK)

def _numOn():
    return kbd.led_on(Keyboard.LED_NUM_LOCK)

def _scrollOn():
    return kbd.led_on(Keyboard.LED_SCROLL_LOCK)

def pressLock(key):
    kbd.press(key)
    kbd.release(key)

def SaveKeyboardLedState():
    variables["$_INITIAL_SCROLLLOCK"] = _scrollOn()
    variables["$_INITIAL_NUMLOCK"] = _numOn()
    variables["$_INITIAL_CAPSLOCK"] = _capsOn()

def RestoreKeyboardLedState():
    if(variables["$_INITIAL_CAPSLOCK"] != _capsOn()):
        pressLock(Keycode.CAPS_LOCK)
    if(variables["$_INITIAL_NUMLOCK"] != _numOn()):
        pressLock(Keycode.NUM_LOCK)
    if(variables["$_INITIAL_SCROLLLOCK"] != _scrollOn()):
        pressLock(Keycode.SCROLL_LOCK)

duckyKeys = {
    'WINDOWS': Keycode.GUI, 'RWINDOWS': Keycode.RIGHT_GUI, 'GUI': Keycode.GUI, 'RGUI': Keycode.RIGHT_GUI, 'COMMAND': Keycode.GUI, 'RCOMMAND': Keycode.RIGHT_GUI,
    'APP': Keycode.APPLICATION, 'MENU': Keycode.APPLICATION, 'SHIFT': Keycode.SHIFT, 'RSHIFT': Keycode.RIGHT_SHIFT,
    'ALT': Keycode.ALT, 'RALT': Keycode.RIGHT_ALT, 'OPTION': Keycode.ALT, 'ROPTION': Keycode.RIGHT_ALT, 'CONTROL': Keycode.CONTROL, 'CTRL': Keycode.CONTROL, 'RCTRL': Keycode.RIGHT_CONTROL,
    'DOWNARROW': Keycode.DOWN_ARROW, 'DOWN': Keycode.DOWN_ARROW, 'LEFTARROW': Keycode.LEFT_ARROW,
    'LEFT': Keycode.LEFT_ARROW, 'RIGHTARROW': Keycode.RIGHT_ARROW, 'RIGHT': Keycode.RIGHT_ARROW,
    'UPARROW': Keycode.UP_ARROW, 'UP': Keycode.UP_ARROW, 'BREAK': Keycode.PAUSE,
    'PAUSE': Keycode.PAUSE, 'CAPSLOCK': Keycode.CAPS_LOCK, 'DELETE': Keycode.DELETE,
    'END': Keycode.END, 'ESC': Keycode.ESCAPE, 'ESCAPE': Keycode.ESCAPE, 'HOME': Keycode.HOME,
    'INSERT': Keycode.INSERT, 'NUMLOCK': Keycode.KEYPAD_NUMLOCK, 'PAGEUP': Keycode.PAGE_UP,
    'PAGEDOWN': Keycode.PAGE_DOWN, 'PRINTSCREEN': Keycode.PRINT_SCREEN, 'ENTER': Keycode.ENTER,
    'SCROLLLOCK': Keycode.SCROLL_LOCK, 'SPACE': Keycode.SPACE, 'TAB': Keycode.TAB,
    'BACKSPACE': Keycode.BACKSPACE,
    'A': Keycode.A, 'B': Keycode.B, 'C': Keycode.C, 'D': Keycode.D, 'E': Keycode.E,
    'F': Keycode.F, 'G': Keycode.G, 'H': Keycode.H, 'I': Keycode.I, 'J': Keycode.J,
    'K': Keycode.K, 'L': Keycode.L, 'M': Keycode.M, 'N': Keycode.N, 'O': Keycode.O,
    'P': Keycode.P, 'Q': Keycode.Q, 'R': Keycode.R, 'S': Keycode.S, 'T': Keycode.T,
    'U': Keycode.U, 'V': Keycode.V, 'W': Keycode.W, 'X': Keycode.X, 'Y': Keycode.Y,
    'Z': Keycode.Z, 'F1': Keycode.F1, 'F2': Keycode.F2, 'F3': Keycode.F3,
    'F4': Keycode.F4, 'F5': Keycode.F5, 'F6': Keycode.F6, 'F7': Keycode.F7,
    'F8': Keycode.F8, 'F9': Keycode.F9, 'F10': Keycode.F10, 'F11': Keycode.F11,
    'F12': Keycode.F12, 'F13': Keycode.F13, 'F14': Keycode.F14, 'F15': Keycode.F15,
    'F16': Keycode.F16, 'F17': Keycode.F17, 'F18': Keycode.F18, 'F19': Keycode.F19,
    'F20': Keycode.F20, 'F21': Keycode.F21, 'F22': Keycode.F22, 'F23': Keycode.F23,
    'F24': Keycode.F24
}
duckyConsumerKeys = {
    'MK_VOLUP': ConsumerControlCode.VOLUME_INCREMENT, 'MK_VOLDOWN': ConsumerControlCode.VOLUME_DECREMENT, 'MK_MUTE': ConsumerControlCode.MUTE,
    'MK_NEXT': ConsumerControlCode.SCAN_NEXT_TRACK, 'MK_PREV': ConsumerControlCode.SCAN_PREVIOUS_TRACK,
    'MK_PP': ConsumerControlCode.PLAY_PAUSE, 'MK_STOP': ConsumerControlCode.STOP
}

variables = {"$_RANDOM_MIN": 0, "$_RANDOM_MAX": 65535,"$_EXFIL_MODE_ENABLED": False,"$_EXFIL_LEDS_ENABLED": False,"$_INITIAL_SCROLLLOCK": False, "$_INITIAL_NUMLOCK": False, "$_INITIAL_CAPSLOCK": False}
internalVariables = {"$_CAPSLOCK_ON": _capsOn, "$_NUMLOCK_ON": _numOn, "$_SCROLLLOCK_ON": _scrollOn}
defines = {}
functions = {}

letters = "abcdefghijklmnopqrstuvwxyz"
numbers = "0123456789"
specialChars = "!@#$%^&*()"

class IF:
    def __init__(self, condition, codeIter):
        self.condition = condition
        self.codeIter = list(codeIter)
        self.lastIfResult = None

    def _exitIf(self):
        _depth = 0
        while self.codeIter:
            line = self.codeIter.pop(0).strip()
            if line.upper().startswith("END_IF"):
                _depth -= 1
            elif line.upper().startswith("IF"):
                _depth += 1
            if _depth < 0:
                break
        return iter(self.codeIter)

    async def runIf(self):
        if isinstance(self.condition, str):
            self.lastIfResult = evaluateExpression(self.condition)
        elif isinstance(self.condition, bool):
            self.lastIfResult = self.condition
        else:
            raise ValueError("Invalid condition type")

        depth = 0
        while self.codeIter:
            line = self.codeIter.pop(0).strip()
            if line == "":
                continue

            upper = line.upper()
            if upper.startswith("IF"):
                depth += 1
            elif upper.startswith("END_IF"):
                if depth == 0:
                    return (iter(self.codeIter), -1)
                depth -= 1
            elif upper.startswith("ELSE") and depth == 0:
                if self.lastIfResult is False:
                    rest = line[4:].strip()
                    if rest.upper().startswith("IF"):
                        nestedCondition = _getIfCondition(rest)
                        remIter, self.lastIfResult = await IF(nestedCondition, self.codeIter).runIf()
                        self.codeIter = list(remIter)
                        if self.lastIfResult == -1 or self.lastIfResult == True:
                            return (iter(self.codeIter), True)
                    else:
                        remIter, res = await IF(True, self.codeIter).runIf()
                        return (remIter, res)
                else:
                    self._exitIf()
                    break
            elif self.lastIfResult:
                self.codeIter = list(await parseLine(line, iter(self.codeIter)))
        return (iter(self.codeIter), self.lastIfResult)

def _getIfCondition(line):
    return str(line)[2:-4].strip()

def _isCodeBlock(line):
    line = line.upper().strip()
    if line.startswith("IF") or line.startswith("WHILE"):
        return True
    return False

def _getCodeBlock(linesIter):
    """Returns the code block starting at the given line."""
    code = []
    depth = 1
    for line in linesIter:
        line = line.strip()
        if line.upper().startswith("END_"):
            depth -= 1
        elif _isCodeBlock(line):
            depth += 1
        if depth <= 0:
            break
        code.append(line)
    return code

def replaceBooleans(text):
    text = re.sub(r'[Tt][Rr][Uu][Ee]', 'True', text)
    text = re.sub(r'[Ff][Aa][Ll][Ss][Ee]', 'False', text)
    return text

def evaluateExpression(expression):
    """Evaluates an expression with variables and returns the result."""
    expression = replaceVariables(expression)
    expression = replaceBooleans(expression)

    expression = expression.replace("^", "**")
    expression = expression.replace("&&", "and")
    expression = expression.replace("||", "or")

    expression = expression.replace("TRUE", "True")
    expression = expression.replace("FALSE", "False")

    return eval(expression, {}, variables)

def deepcopy(List):
    return List[:]

def convertLine(line):
    commands = []
    for key in filter(None, line.split(" ")):
        key = key.upper()
        command_keycode = duckyKeys.get(key, None)
        command_consumer_keycode = duckyConsumerKeys.get(key, None)
        if command_keycode is not None:
            commands.append(command_keycode)
        elif command_consumer_keycode is not None:
            commands.append(1000 + command_consumer_keycode)
        elif hasattr(Keycode, key):
            commands.append(getattr(Keycode, key))
        else:
            print(f"Unknown key: <{key}>")
    return commands

def runScriptLine(line):
    keys = convertLine(line)
    for k in keys:
        if k > 1000:
            consumerControl.press(int(k - 1000))
        else:
            kbd.press(k)
    for k in reversed(keys):
        if k > 1000:
            consumerControl.release()
        else:
            kbd.release(k)

def sendString(line):
    layout.write(line)

def replaceVariables(line):
    for var in variables:
        line = line.replace(var, str(variables[var]))
    for var in internalVariables:
        line = line.replace(var, str(internalVariables[var]()))
    return line

def replaceDefines(line):
    for define, value in defines.items():
        line = line.replace(define, value)
    return line

async def parseLine(line, script_lines):
    global defaultDelay, variables, functions, defines
    line = line.strip()
    if not line:
        return script_lines
    line = line.replace("$_RANDOM_INT", str(random.randint(int(variables.get("$_RANDOM_MIN", 0)), int(variables.get("$_RANDOM_MAX", 65535)))))
    line = replaceDefines(line)
    if line[:10] == "INJECT_MOD":
        line = line[11:]
    elif line.startswith("REM_BLOCK"):
        while not line.startswith("END_REM"):
            line = next(script_lines).strip()
    elif line[0:3] == "REM":
        pass
    elif line.startswith("HOLD"):
        key = line[5:].strip().upper()
        commandKeycode = duckyKeys.get(key, None)
        if commandKeycode:
            kbd.press(commandKeycode)
        else:
            print(f"Unknown key to HOLD: <{key}>")
    elif line.startswith("RELEASE"):
        key = line[8:].strip().upper()
        commandKeycode = duckyKeys.get(key, None)
        if commandKeycode:
            kbd.release(commandKeycode)
        else:
            print(f"Unknown key to RELEASE: <{key}>")
    elif line[0:5] == "DELAY":
        line = replaceVariables(line)
        await asyncio.sleep(float(line[6:]) / 1000)
    elif line == "STRINGLN":
        line = next(script_lines).strip()
        line = replaceVariables(line)
        while not line.startswith("END_STRINGLN"):
            sendString(line)
            kbd.press(Keycode.ENTER)
            kbd.release(Keycode.ENTER)
            line = next(script_lines).strip()
            line = replaceVariables(line)
            line = replaceDefines(line)
    elif line[0:8] == "STRINGLN":
        sendString(replaceVariables(line[9:]))
        kbd.press(Keycode.ENTER)
        kbd.release(Keycode.ENTER)
    elif line == "STRING":
        line = next(script_lines).strip()
        line = replaceVariables(line)
        while not line.startswith("END_STRING"):
            sendString(line)
            line = next(script_lines).strip()
            line = replaceVariables(line)
            line = replaceDefines(line)
    elif line[0:6] == "STRING":
        sendString(replaceVariables(line[7:]))
    elif line[0:5] == "PRINT":
        line = replaceVariables(line[6:])
        print("[SCRIPT]: " + line)
    elif line[0:6] == "IMPORT":
        await runScript(line[7:].strip(), _is_import=True)
    elif line[0:13] == "DEFAULT_DELAY":
        defaultDelay = int(line[14:]) * 10
    elif line[0:12] == "DEFAULTDELAY":
        defaultDelay = int(line[13:]) * 10
    elif line[:7] == "LED_OFF":
        _set_led_state(False)
    elif line[:5] == "LED_R":
        _set_led_state(True)
    elif line[:5] == "LED_G":
        _set_led_state(True)
    elif line[0:3] == "LED":
        _toggle_led_state()
    elif line[0:21] == "WAIT_FOR_BUTTON_PRESS":
        button_pressed = False
        while not button_pressed:
            button1.update()
            if button1.fell:
                print("Button 1 pushed")
                button_pressed = True
            await asyncio.sleep(0.02)
    elif line.startswith("VAR"):
        match = re.match(r"VAR\s+\$(\w+)\s*=\s*(.+)", line)
        if match:
            varName = f"${match.group(1)}"
            value = evaluateExpression(match.group(2))
            variables[varName] = value
        else:
            raise SyntaxError(f"Invalid variable declaration: {line}")
    elif line.startswith("$"):
        match = re.match(r"\$(\w+)\s*=\s*(.+)", line)
        if match:
            varName = f"${match.group(1)}"
            expression = match.group(2)
            value = evaluateExpression(expression)
            variables[varName] = value
        else:
            raise SyntaxError(f"Invalid variable update, declare variable first: {line}")
    elif line.startswith("DEFINE"):
        defineLocation = line.find(" ")
        valueLocation = line.find(" ", defineLocation + 1)
        defineName = line[defineLocation + 1:valueLocation]
        defineValue = line[valueLocation + 1:]
        defines[defineName] = defineValue
    elif line.startswith("FUNCTION"):
        func_name = line.split()[1]
        functions[func_name] = []
        line = next(script_lines).strip()
        while line != "END_FUNCTION":
            functions[func_name].append(line)
            line = next(script_lines).strip()
    elif line.startswith("WHILE"):
        condition = line[5:].strip()
        loopCode = list(_getCodeBlock(script_lines))
        while evaluateExpression(condition) == True:
            currentIterCode = deepcopy(loopCode)
            while currentIterCode:
                loopLine = currentIterCode.pop(0)
                currentIterCode = list(await parseLine(loopLine, iter(currentIterCode)))
            await asyncio.sleep(0)
    elif line.upper().startswith("IF"):
        script_lines, ret = await IF(_getIfCondition(line), script_lines).runIf()
        print(f"IF returned {ret} code")
    elif line.upper().startswith("END_IF"):
        pass
    elif line == "RANDOM_LOWERCASE_LETTER":
        sendString(random.choice(letters))
    elif line == "RANDOM_UPPERCASE_LETTER":
        sendString(random.choice(letters.upper()))
    elif line == "RANDOM_LETTER":
        sendString(random.choice(letters + letters.upper()))
    elif line == "RANDOM_NUMBER":
        sendString(random.choice(numbers))
    elif line == "RANDOM_SPECIAL":
        sendString(random.choice(specialChars))
    elif line == "RANDOM_CHAR":
        sendString(random.choice(letters + letters.upper() + numbers + specialChars))
    elif line == "VID_RANDOM" or line == "PID_RANDOM":
        for _ in range(4):
            sendString(random.choice("0123456789ABCDEF"))
    elif line == "MAN_RANDOM" or line == "PROD_RANDOM":
        for _ in range(12):
            sendString(random.choice(letters + letters.upper() + numbers))
    elif line == "SERIAL_RANDOM":
        for _ in range(12):
            sendString(random.choice(letters + letters.upper() + numbers + specialChars))
    elif line == "RESET":
        kbd.release_all()
    elif line == "SAVE_HOST_KEYBOARD_LOCK_STATE":
        SaveKeyboardLedState()
    elif line == "RESTORE_HOST_KEYBOARD_LOCK_STATE":
        RestoreKeyboardLedState()
    elif line == "WAIT_FOR_SCROLL_CHANGE":
        last_scroll_state = _scrollOn()
        while True:
            current_scroll_state = _scrollOn()
            if current_scroll_state != last_scroll_state:
                break
            await asyncio.sleep(0.01)
    elif line in functions:
        updated_lines = []
        inside_while_block = False
        func_iter = iter(functions[line])
        for func_line in func_iter:
            if func_line.startswith("WHILE"):
                inside_while_block = True
                updated_lines.append(func_line)
            elif func_line.startswith("END_WHILE"):
                inside_while_block = False
                updated_lines.append(func_line)
                await parseLine(updated_lines[0], iter(updated_lines[1:]))
                updated_lines = []
            elif inside_while_block:
                updated_lines.append(func_line)
            elif not (func_line.startswith("END_WHILE") or func_line.startswith("WHILE")):
                await parseLine(func_line, func_iter)
    else:
        runScriptLine(line)

    return script_lines

kbd = Keyboard(usb_hid.devices)
consumerControl = ConsumerControl(usb_hid.devices)
layout = KeyboardLayout(kbd)

def getProgrammingStatus():
    # see setup mode for instructions
    progStatus = not progStatusPin.value
    return progStatus

defaultDelay = 0
_script_running = False
_current_script = None
_last_script = None
_last_error = None
_script_queue = []

def resolve_payload_path(filename):
    """Resolve a payload filename on '/', supporting .dd and .dd.txt fallback."""
    if not filename:
        return None
    name = filename.strip()
    if "/" in name or "\\" in name or ".." in name:
        return None
    try:
        files = os.listdir()
    except OSError:
        return None
    if name in files:
        return name
    if not name.endswith(".txt") and (name + ".txt") in files:
        return name + ".txt"
    return None

def list_payload_files():
    """Return sorted list of available payload files."""
    try:
        files = [f for f in os.listdir() if ".dd" in f and not f.endswith(".tmp")]
    except OSError:
        return []
    files.sort(key=lambda f: (0 if f == "payload.dd" else 1, f.lower()))
    return files

def get_pin_selected_payload():
    """Return (filename, pin_label) if a hardware payload pin is grounded, else (None, None)."""
    pin_map = (
        (payload1Pin, "payload.dd", "GP4"),
        (payload2Pin, "payload2.dd", "GP5"),
        (payload3Pin, "payload3.dd", "GP10"),
        (payload4Pin, "payload4.dd", "GP11"),
    )
    for pin, default_name, label in pin_map:
        if not pin.value:
            resolved = resolve_payload_path(default_name)
            return (resolved if resolved else default_name, label)
    return (None, None)

def get_saved_payload():
    """Read the software-selected active payload from ACTIVE_PAYLOAD_FILE if valid."""
    try:
        with open(ACTIVE_PAYLOAD_FILE, "r", encoding="utf-8") as f:
            saved = f.read().strip()
        return resolve_payload_path(saved)
    except OSError:
        return None

def set_saved_payload(filename):
    """Persist software-selected active payload to ACTIVE_PAYLOAD_FILE."""
    resolved = resolve_payload_path(filename)
    if not resolved:
        return (False, "Payload file not found: " + str(filename))

    changed_ro = False
    try:
        mnt = storage.getmount("/")
        if mnt.readonly:
            storage.remount("/", readonly=False)
            changed_ro = True
        with open(ACTIVE_PAYLOAD_FILE, "w", encoding="utf-8") as f:
            f.write(resolved + "\n")
            f.flush()
        return (True, resolved)
    except RuntimeError:
        return (False, "Filesystem is read-only (USB drive enabled). Disable USB drive to save selection.")
    except OSError as e:
        return (False, str(e))
    finally:
        if changed_ro:
            try:
                storage.remount("/", readonly=True)
            except Exception:
                pass

def get_active_payload_info():
    """Describe which payload is active and why (pin override, saved, or default)."""
    pin_payload, pin_label = get_pin_selected_payload()
    if pin_payload:
        return {"payload": pin_payload, "source": "pin", "pin": pin_label}

    saved = get_saved_payload()
    if saved:
        return {"payload": saved, "source": "saved", "pin": None}

    default_payload = resolve_payload_path("payload.dd")
    if default_payload:
        return {"payload": default_payload, "source": "default", "pin": None}

    all_payloads = list_payload_files()
    if all_payloads:
        return {"payload": all_payloads[0], "source": "default", "pin": None}

    return {"payload": "payload.dd", "source": "default", "pin": None}

def selectPayload():
    """Select the payload to run based on hardware pins, saved config, or default."""
    return get_active_payload_info()["payload"]

def queue_script(filename):
    """Queue a payload script for asynchronous execution. Safe to call from WSGI."""
    resolved = resolve_payload_path(filename)
    if not resolved:
        return (False, "Payload not found: " + str(filename))
    if len(_script_queue) >= 4:
        return (False, "Execution queue is full")
    if _script_queue and _script_queue[-1] == resolved:
        return (True, resolved)
    _script_queue.append(resolved)
    return (True, resolved)

def get_runner_status():
    return {
        "running": _script_running,
        "current": _current_script,
        "queued": list(_script_queue),
        "last_script": _last_script,
        "last_error": _last_error,
    }

async def runScript(file, _is_import=False):
    global defaultDelay, _script_running, _current_script, _last_script, _last_error

    resolved = resolve_payload_path(file) or file
    if not _is_import:
        while _script_running:
            await asyncio.sleep(0.05)
        _script_running = True
        _current_script = resolved
        _last_error = None
        defaultDelay = 0

    restart = True
    try:
        while restart:
            restart = False
            with open(resolved, "r", encoding="utf-8") as f:
                script_lines = iter(f.readlines())
                previousLine = ""
                while True:
                    try:
                        raw_line = next(script_lines)
                    except StopIteration:
                        break
                    line = raw_line.rstrip("\r\n")
                    stripped = line.strip()
                    print(f"runScript: {line}")
                    if stripped.startswith("REPEAT"):
                        count = int(stripped[6:].strip())
                        for _ in range(count):
                            await parseLine(previousLine, script_lines)
                            await asyncio.sleep(float(defaultDelay) / 1000)
                    elif stripped.startswith("RESTART_PAYLOAD"):
                        restart = True
                        break
                    elif stripped.startswith("STOP_PAYLOAD"):
                        restart = False
                        break
                    else:
                        script_lines = await parseLine(line, script_lines)
                        if stripped:
                            previousLine = line
                    await asyncio.sleep(float(defaultDelay) / 1000)
    except OSError as e:
        _last_error = f"Unable to open file {resolved}: {e}"
        print("Unable to open file", resolved)
    except Exception as e:
        _last_error = str(e)
        print("Error running script", resolved, ":", e)
    finally:
        if not _is_import:
            try:
                kbd.release_all()
            except Exception:
                pass
            _last_script = resolved
            _current_script = None
            _script_running = False

async def process_script_queue():
    """Background task that executes queued scripts without blocking the web server."""
    print("starting process_script_queue")
    while True:
        try:
            if _script_queue and not _script_running:
                next_file = _script_queue.pop(0)
                print("Executing queued payload:", next_file)
                await runScript(next_file)
        except Exception as e:
            print("Queue error:", e)
        await asyncio.sleep(0.02)

async def blink_led(led):
    print("Blink")
    if(board.board_id == 'raspberry_pi_pico' or board.board_id == 'raspberry_pi_pico2'):
        await blink_pico_led(led)
    elif(board.board_id == 'raspberry_pi_pico_w' or board.board_id == 'raspberry_pi_pico2_w'):
        await blink_pico_w_led(led)

async def blink_pico_led(led):
    print("starting blink_pico_led")
    led_state = False
    while True:
        if(variables.get("$_EXFIL_LEDS_ENABLED")):
            led.duty_cycle = 65535
        else:
            if led_state:
                for i in range(100):
                    if i < 50:
                        led.duty_cycle = int(i * 2 * 65535 / 100)
                    await asyncio.sleep(0.01)
                led_state = False
            else:
                for i in range(100):
                    if i >= 50:
                        led.duty_cycle = 65535 - int((i - 50) * 2 * 65535 / 100)
                    await asyncio.sleep(0.01)
                led_state = True
        await asyncio.sleep(0.02)

async def blink_pico_w_led(led):
    print("starting blink_pico_w_led")
    led_state = False
    while True:
        try:
            if(variables.get("$_EXFIL_LEDS_ENABLED")):
                led.value = 1
            else:
                led_state = not led_state
                led.value = 1 if led_state else 0
        except Exception:
            pass
        await asyncio.sleep(0.5)

async def monitor_buttons(button1):
    print("starting monitor_buttons")
    button1Down = False
    while True:
        try:
            button1.update()
            if button1.fell:
                print("Button 1 pushed")
                button1Down = True
            if button1.rose:
                print("Button 1 released")
                if button1Down:
                    payload = selectPayload()
                    print("Queueing button payload:", payload)
                    queue_script(payload)
                button1Down = False
        except Exception as e:
            print("Button monitor error:", e)
        await asyncio.sleep(0.02)

async def monitor_led_changes():
    print("starting monitor_led_changes")

    while True:
        if variables.get("$_EXFIL_MODE_ENABLED"):
            try:
                bit_list = []
                last_caps_state = _capsOn()
                last_num_state = _numOn()
                last_scroll_state = _scrollOn()

                with open("loot.bin", "ab") as file:
                    while variables.get("$_EXFIL_MODE_ENABLED"):
                        caps_state = _capsOn()
                        num_state = _numOn()
                        scroll_state = _scrollOn()

                        if caps_state != last_caps_state:
                            bit_list.append(0)
                            last_caps_state = caps_state

                        elif num_state != last_num_state:
                            bit_list.append(1)
                            last_num_state = num_state

                        if len(bit_list) == 8:
                            byte = 0
                            for b in bit_list:
                                byte = (byte << 1) | b
                            file.write(bytes([byte]))
                            bit_list = []

                        if scroll_state != last_scroll_state:
                            variables["$_EXFIL_LEDS_ENABLED"] = False
                            break

                        await asyncio.sleep(0.001)
            except Exception as e:
                print(f"Error occurred: {e}")

        await asyncio.sleep(0.05)
