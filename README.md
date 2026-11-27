# Wingflight sniffers

Debug tools that read what a Wingflight flight controller sees on its buses, over the
controller's USB port. The firmware keeps the capture; these tools switch it on, poll it
over MSP and print the frames.

| Sniffer | MSP command | Firmware | What it captures |
| --- | --- | --- | --- |
| `fbus` | `MSP2_WING_FBUS_SNIFFER` (0x5F3C) | [wingflight-firmware#290](https://github.com/WingFlight/wingflight-firmware/pull/290) | Frames between the radio and the devices on the FBUS master line |

## Use

Python 3.8+ and `pip install -r requirements.txt`. Close the Configurator first: only one
program can hold the flight controller's port.

```text
python sniff.py fbus                        first flight controller found, until Ctrl+C
python sniff.py fbus --port COM31 --seconds 30 --out capture.txt
python sniff.py fbus --all                  also telemetry frames and their polls
python sniff.py fbus --json                 one JSON object per frame, for scripts
```

The firmware stops capturing 5 s after the last poll, and when the tool exits, so nothing
keeps running on the flight controller.

## The FBUS sniffer

Each line is one frame, with the time from the first frame, where it was seen, the
physical ID (without check bits), the frame type, the App ID, and for reads, writes and
responses the field and its value:

```text
   0.000 radio->fc phy=1B READ  app=6806 field=21 value=0      (0x000000)
   0.001 fc->dev   phy=00 READ  app=6806 field=21 value=0      (0x000000)
   0.003 fc->dev   phy=00 DATA  app=6806 data=00000000
   0.004 dev->fc   phy=00 RESP  app=6806 field=21 value=1      (0x000001)
   0.028 fc->radio phy=1B RESP  app=6806 field=21 value=1      (0x000001)
```

That is Ethos reading an XAct servo's deadband through the flight controller: the radio
sends the read to `0x1B`, the controller sends it to the servo at its own ID (`0x00`),
polls it for the answer, and sends the answer back under `0x1B`.

| Direction | Meaning |
| --- | --- |
| `radio->fc` | A request from the radio for a device on the line. `NOT RELAYED`: the controller did not pass it on (no device with that ID or App ID, or a write two devices would act on) |
| `fc->dev` | Sent on the FBUS master line |
| `dev->fc` | Received on the FBUS master line |
| `fc->radio` | Sent back to the radio |

By default only configuration traffic is kept: reads (`0x30`), writes (`0x31`),
responses (`0x32`), work/idle and the polls that collect an answer. `--all` adds
telemetry, which is about one frame every 6 ms per direction and fills the controller's
64-frame buffer if the tool cannot keep up: dropped frames are reported.

The radio repeats a request until it is answered, so an unanswered read shows several
times.

## Adding a sniffer

1. In the firmware: a capture behind its own MSP command, off until polled and stopping
   on its own when the polls stop (see `drivers/fbus_sniffer.c`).
2. Here: a module in `sniffers/` with `NAME`, `COMMAND`, `add_arguments()`,
   `request_payload()`, `parse_reply()` and `format_frame()` (see `sniffers/fbus.py`), added to
   `SNIFFERS` in `sniffers/__init__.py`. `sniff.py` then offers it as a subcommand.
3. A row in the table at the top of this file.
