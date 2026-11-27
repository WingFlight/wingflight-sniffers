"""MSP v2 over a flight controller's USB serial port."""
import struct
import time

import serial
import serial.tools.list_ports

# STM32 virtual COM port, as Wingflight flight controllers enumerate
FC_USB_IDS = {(0x0483, 0x5740)}

MSP_API_VERSION = 1


class MspError(IOError):
    pass


def crc8_dvb_s2(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0xD5) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def find_fc_port():
    """The first serial port that looks like a flight controller, or None."""
    for port in serial.tools.list_ports.comports():
        if (port.vid, port.pid) in FC_USB_IDS:
            return port.device
    return None


class Msp:
    def __init__(self, port, baud=115200):
        self.serial = serial.Serial(port, baud, timeout=0.05)
        # the USB port drops what is written right after it opens
        time.sleep(0.5)
        self.serial.reset_input_buffer()
        self.buffer = b""

    def close(self):
        self.serial.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def request(self, command, payload=b"", timeout=1.0, retries=0):
        """Sends a command, returns the reply payload."""
        for attempt in range(retries + 1):
            try:
                return self._request(command, payload, timeout)
            except TimeoutError:
                if attempt == retries:
                    raise

    def api_version(self):
        reply = self.request(MSP_API_VERSION, retries=4)
        return reply[0], reply[1], reply[2]

    def _request(self, command, payload, timeout):
        body = struct.pack("<BHH", 0, command, len(payload)) + payload
        self.serial.write(b"$X<" + body + bytes([crc8_dvb_s2(body)]))
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.buffer += self.serial.read(self.serial.in_waiting or 1)
            start = self.buffer.find(b"$X")
            if start < 0:
                self.buffer = self.buffer[-1:]
                continue
            if len(self.buffer) < start + 8:
                continue
            kind = self.buffer[start + 2:start + 3]
            _, reply_command, size = struct.unpack_from("<BHH", self.buffer, start + 3)
            end = start + 8 + size + 1
            if len(self.buffer) < end:
                continue
            frame = self.buffer[start + 3:end - 1]
            valid = crc8_dvb_s2(frame) == self.buffer[end - 1]
            self.buffer = self.buffer[end:]
            if not valid:
                raise MspError("bad CRC in the reply to 0x%04X" % command)
            if reply_command != command:
                continue
            if kind == b"!":
                raise MspError("the FC refused command 0x%04X (not in this firmware?)" % command)
            return frame[5:]
        raise TimeoutError("no reply to 0x%04X" % command)
