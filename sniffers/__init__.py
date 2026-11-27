"""Sniffers: one module per capture the firmware offers over MSP.

Each module has NAME, COMMAND, add_arguments(parser), request_payload(args, capture),
parse_reply(reply) -> (status, frames) and format_frame(frame, first_ms). See fbus.py.
"""
from . import crsf, fbus

SNIFFERS = {module.NAME: module for module in (fbus, crsf)}
