"""FBUS sniffer: MSP2_WING_FBUS_SNIFFER (wingflight-firmware drivers/fbus_sniffer.h).

The frames passing through the flight controller between the radio and the devices on
its FBUS master line: requests from the radio, what is sent to and received from the
device, and the answers sent back.
"""
import struct

NAME = "fbus"
COMMAND = 0x5F3C
PAYLOAD_VERSION = 1

FLAG_ON = 0x01
FLAG_ALL = 0x02     # also telemetry data frames and polls

DIRECTIONS = {0: "radio->fc", 1: "fc->dev", 2: "dev->fc", 3: "fc->radio"}
NOT_RELAYED = 0x80

FRAME_IDS = {0x10: "DATA", 0x20: "WORK", 0x21: "IDLE", 0x30: "READ", 0x31: "WRITE", 0x32: "RESP"}
PARAMETER_FRAME_IDS = (0x30, 0x31, 0x32)

HEADER = struct.Struct("<BBIHBB")
FRAME = struct.Struct("<IBBBHI")


def add_arguments(parser):
    parser.add_argument("--all", action="store_true", help="also telemetry frames and their polls")


def request_payload(args, capture=True):
    """The request: capture (on, with the filter) or stop."""
    if not capture:
        return bytes([0])
    return bytes([FLAG_ON | (FLAG_ALL if args.all else 0)])


def parse_reply(reply):
    """Returns (status, frames): status has on, time_ms, dropped, left; each frame is a dict."""
    version, flags, time_ms, dropped, left, count = HEADER.unpack_from(reply, 0)
    if version != PAYLOAD_VERSION:
        raise ValueError("FBUS sniffer payload version %d, expected %d" % (version, PAYLOAD_VERSION))
    status = {"on": bool(flags & FLAG_ON), "time_ms": time_ms, "dropped": dropped, "left": left}
    frames = []
    offset = HEADER.size
    for _ in range(count):
        t, direction, phy_id, frame_id, app_id, data = FRAME.unpack_from(reply, offset)
        offset += FRAME.size
        frame = {
            "time_ms": t,
            "direction": DIRECTIONS.get(direction & 0x7F, str(direction & 0x7F)),
            "relayed": not direction & NOT_RELAYED,
            "phy_id": phy_id,
            "frame_id": frame_id,
            "app_id": app_id,
            "data": data,
        }
        if frame_id in PARAMETER_FRAME_IDS:
            # field ID in the first data byte, its value in the next ones
            frame["field"] = data & 0xFF
            frame["value"] = data >> 8
        frames.append(frame)
    return status, frames


def format_frame(frame, first_ms):
    kind = FRAME_IDS.get(frame["frame_id"], "%02X" % frame["frame_id"])
    if "field" in frame:
        detail = "field=%02X value=%-6d (0x%06X)" % (frame["field"], frame["value"], frame["value"])
    else:
        detail = "data=%08X" % frame["data"]
    return "%8.3f %-9s phy=%02X %-5s app=%04X %s%s" % (
        (frame["time_ms"] - first_ms) / 1000.0, frame["direction"], frame["phy_id"], kind, frame["app_id"],
        detail, "" if frame["relayed"] else "  NOT RELAYED")
