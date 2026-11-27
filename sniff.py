"""Capture what a Wingflight flight controller sees on one of its buses, over USB.

usage:
    python sniff.py fbus                      first flight controller found, until Ctrl+C
    python sniff.py fbus --port COM31 --all --seconds 30 --out capture.txt
    python sniff.py fbus --json               one JSON object per frame
"""
import argparse
import json
import sys
import time

from sniffers import SNIFFERS
from sniffers.msp import Msp, find_fc_port

POLL_IDLE_S = 0.05


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="sniffer", required=True)
    for name, module in SNIFFERS.items():
        p = sub.add_parser(name, help=module.__doc__.strip().splitlines()[0])
        p.add_argument("--port", help="serial port of the flight controller (default: the first one found)")
        p.add_argument("--seconds", type=float, default=0, help="stop after N seconds (default: until Ctrl+C)")
        p.add_argument("--out", help="also append the output to this file")
        p.add_argument("--json", action="store_true", help="one JSON object per line instead of text")
        module.add_arguments(p)
    args = parser.parse_args()
    module = SNIFFERS[args.sniffer]

    port = args.port or find_fc_port()
    if not port:
        sys.exit("no flight controller found on USB; give --port")

    out = open(args.out, "a", encoding="utf-8") if args.out else None

    def emit(line):
        print(line, flush=True)
        if out:
            out.write(line + "\n")
            out.flush()

    with Msp(port) as msp:
        api = msp.api_version()
        print("[sniff] %s on %s, MSP API %d.%d.%d" % (args.sniffer, port, *api), file=sys.stderr, flush=True)
        start = time.time()
        first_ms = None
        try:
            while not args.seconds or time.time() - start < args.seconds:
                status, frames = module.parse_reply(msp.request(module.COMMAND, module.request_payload(args)))
                if status["dropped"]:
                    emit(json.dumps({"dropped": status["dropped"]}) if args.json
                         else "[sniff] %d frames dropped" % status["dropped"])
                for frame in frames:
                    if first_ms is None:
                        first_ms = frame["time_ms"]
                    emit(json.dumps(frame) if args.json else module.format_frame(frame, first_ms))
                if not status["left"]:
                    time.sleep(POLL_IDLE_S)
        except KeyboardInterrupt:
            pass
        finally:
            try:
                msp.request(module.COMMAND, module.request_payload(args, capture=False))
            except Exception:
                pass
            if out:
                out.close()


if __name__ == "__main__":
    main()
