"""CRSF sniffer: MSP2_WING_CRSF_SNIFFER (wingflight-firmware drivers/crsf_sniffer.h).

The frames the flight controller's CRSF sensors port receives, whole: their bytes,
whether the CRC matched, and whether the sensor decoder used them.
"""
import struct

NAME = "crsf"
COMMAND = 0x5F3D
PAYLOAD_VERSION = 1

FLAG_ON = 0x01
FLAG_BAD_CRC = 0x02     # also frames with a bad CRC

CRC_OK = 0x01
DECODED = 0x02
SKIPPED = 0x04          # CRC fine, but lost: the decoder had not taken the previous frame

FRAME_TYPES = {
    0x02: "GPS", 0x07: "VARIO", 0x08: "BATTERY", 0x09: "BARO_ALT", 0x0B: "HEARTBEAT",
    0x0C: "RPM", 0x0D: "TEMP", 0x0E: "CELLS", 0x14: "LINK_STATS", 0x16: "RC_CHANNELS",
    0x1C: "LINK_RX", 0x1D: "LINK_TX", 0x1E: "ATTITUDE", 0x21: "FLIGHT_MODE",
    0x28: "PING", 0x29: "DEVICE_INFO", 0x2B: "PARAM_ENTRY", 0x2C: "PARAM_READ",
    0x2D: "PARAM_WRITE", 0x32: "COMMAND", 0x7A: "MSP_REQ", 0x7B: "MSP_RESP",
    0x7C: "MSP_WRITE", 0x88: "CUSTOM",
}

HEADER = struct.Struct("<BBIHBB")
FRAME_HEADER = struct.Struct("<IBB")


def add_arguments(parser):
    parser.add_argument("--bad-crc", action="store_true", help="also frames with a bad CRC")
    parser.add_argument("--type", type=lambda v: int(v, 0), default=0,
                        help="only this frame type, e.g. 0x08 (default: every type)")


def request_payload(args, capture=True):
    """The request: capture (on, with the filters) or stop."""
    if not capture:
        return bytes([0, 0])
    return bytes([FLAG_ON | (FLAG_BAD_CRC if args.bad_crc else 0), args.type & 0xFF])


def _decode(frame_type, payload):
    """A few readable values for the common sensor frames, else None."""
    try:
        if frame_type == 0x08 and len(payload) >= 8:
            volts, amps = struct.unpack_from(">HH", payload, 0)
            mah = int.from_bytes(payload[4:7], "big")
            return "%.1fV %.1fA %dmAh %d%%" % (volts / 10, amps / 10, mah, payload[7])
        if frame_type == 0x02 and len(payload) >= 15:
            lat, lon, speed, heading, alt, sats = struct.unpack_from(">iiHHHB", payload, 0)
            return "%.6f,%.6f %.1fkm/h %.1fdeg %dm %dsats" % (lat / 1e7, lon / 1e7, speed / 10, heading / 100,
                                                            alt - 1000, sats)
        if frame_type == 0x0E and len(payload) >= 1:
            cells = [struct.unpack_from(">H", payload, 1 + 2 * i)[0] for i in range((len(payload) - 1) // 2)]
            return "src %d cells %s mV" % (payload[0], "/".join(str(c) for c in cells))
        if frame_type == 0x0C and len(payload) >= 1:
            values = [int.from_bytes(payload[1 + 3 * i:4 + 3 * i], "big", signed=True)
                      for i in range((len(payload) - 1) // 3)]
            return "src %d rpm %s" % (payload[0], "/".join(str(v) for v in values))
    except (struct.error, IndexError):
        return None
    return None


def parse_reply(reply):
    """Returns (status, frames): status has on, time_ms, dropped, left; each frame is a dict."""
    version, flags, time_ms, dropped, left, count = HEADER.unpack_from(reply, 0)
    if version != PAYLOAD_VERSION:
        raise ValueError("CRSF sniffer payload version %d, expected %d" % (version, PAYLOAD_VERSION))
    status = {"on": bool(flags & FLAG_ON), "time_ms": time_ms, "dropped": dropped, "left": left}
    frames = []
    offset = HEADER.size
    for _ in range(count):
        t, frame_flags, length = FRAME_HEADER.unpack_from(reply, offset)
        offset += FRAME_HEADER.size
        raw = reply[offset:offset + length]
        offset += length
        frame = {
            "time_ms": t,
            "crc_ok": bool(frame_flags & CRC_OK),
            "decoded": bool(frame_flags & DECODED),
            "skipped": bool(frame_flags & SKIPPED),
            "address": raw[0] if len(raw) > 0 else None,
            "type": raw[2] if len(raw) > 2 else None,
            "bytes": raw.hex(),
        }
        if len(raw) > 3:
            frame["payload"] = raw[3:-1].hex()
            frame["values"] = _decode(raw[2], raw[3:-1])
        frames.append(frame)
    return status, frames


def format_frame(frame, first_ms):
    kind = FRAME_TYPES.get(frame["type"], "%02X" % (frame["type"] or 0))
    state = "ok" if frame["crc_ok"] else "BAD CRC"
    if frame["skipped"]:
        state = "SKIPPED"
    elif frame["crc_ok"] and not frame["decoded"]:
        state = "ok, not decoded"
    detail = frame.get("values") or frame.get("payload", frame["bytes"])
    return "%8.3f addr=%02X %-11s %-15s %s" % ((frame["time_ms"] - first_ms) / 1000.0, frame["address"] or 0,
                                              kind, state, detail)
