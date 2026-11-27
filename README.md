# Wingflight sniffers

Debug tools that read what a Wingflight flight controller sees on its buses, over the
controller's USB port. The firmware keeps the capture; these tools switch it on, poll it
over MSP and print the frames.

| Sniffer | MSP command | Firmware | What it captures |
| --- | --- | --- | --- |
| `fbus` | `MSP2_WING_FBUS_SNIFFER` (0x5F3C) | `USE_FBUS_SNIFFER` ([#290](https://github.com/WingFlight/wingflight-firmware/pull/290)) | Frames between the radio and the devices on the FBUS master line |
| `crsf` | `MSP2_WING_CRSF_SNIFFER` (0x5F3D) | `USE_CRSF_SNIFFER` ([#291](https://github.com/WingFlight/wingflight-firmware/pull/291)) | Frames received on the CRSF sensors port |

**The sniffers are developer options**: release and CI firmware does not have them. Build
a firmware with them, flash it, then use the tools below.

## Building a firmware with the sniffers

In a clone of [wingflight-firmware](https://github.com/WingFlight/wingflight-firmware):

1. **The source**: `master` has both sniffers since
   [#290](https://github.com/WingFlight/wingflight-firmware/pull/290) and
   [#291](https://github.com/WingFlight/wingflight-firmware/pull/291).

   ```text
   git checkout master
   git pull
   ```

2. **The toolchain**, once: `make arm_sdk_install` downloads the ARM compiler the Makefile
   expects into `tools/`. On Windows, build from a MSYS2 or Git Bash shell with `make`.

3. **The target**: the MCU family of the board, one of `STM32F405`, `STM32F411`,
   `STM32F7X2`, `STM32F745`, `STM32G47X`, `STM32H743`. The Configurator shows it, and so
   does the board itself: `MSP_BOARD_INFO` reports e.g. `STM32F7X2` for a NEXUS_XR.

4. **Build with the options.** Make does not notice a change of options, so clean first
   whenever they change:

   ```text
   make clean TARGET=STM32F7X2
   make TARGET=STM32F7X2 OPTIONS="USE_FBUS_SNIFFER USE_CRSF_SNIFFER"
   ```

   `OPTIONS` takes either or both: `USE_FBUS_SNIFFER` needs a board with an FBUS master
   output, `USE_CRSF_SNIFFER` the CRSF sensors port. Without `TARGET`, `make` builds every
   target, which takes much longer.

5. **Flash** `obj/wingflight_<version>_<TARGET>.hex` (e.g.
   `obj/wingflight_4.6.0_STM32F7X2.hex`) with the Configurator's firmware flasher, from a
   local file, as for any build. The board's own configuration is applied on top as usual.

6. **Check**, after closing the Configurator:

   ```text
   python sniff.py fbus --seconds 1
   python sniff.py crsf --seconds 1
   ```

   A firmware built without a sniffer answers its command as unsupported, and the tool
   stops with `the FC refused command 0x5F3C (not in this firmware?)` (0x5F3D for CRSF):
   rebuild with the option.

What the options cost: on STM32F7X2, both together add 1,912 bytes of flash and 1,812 of
RAM. Without them the firmware is the same size as without the sniffer code at all.

## Use

Python 3.8+ and `pip install -r requirements.txt`. Close the Configurator first: only one
program can hold the flight controller's port.

```text
python sniff.py fbus                        first flight controller found, until Ctrl+C
python sniff.py fbus --port COM31 --seconds 30 --out capture.txt
python sniff.py fbus --all                  also telemetry frames and their polls
python sniff.py fbus --json                 one JSON object per frame, for scripts
python sniff.py crsf --type 0x08            CRSF battery frames only
python sniff.py crsf --bad-crc              also frames with a bad CRC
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

## The CRSF sniffer

One line per frame the CRSF sensors port received: time, the address byte, the frame
type, what became of it, and the readable values of battery, GPS, cell and RPM frames
(the payload in hex for the others):

```text
   0.000 addr=EC CELLS       ok              src 0 cells 4112/4146/4128 mV
   0.203 addr=EC CELLS       ok              src 0 cells 4112/4146/4128 mV
```

| State | Meaning |
| --- | --- |
| `ok` | CRC fine, decoded by the sensor driver |
| `SKIPPED` | CRC fine, but lost: the driver holds one frame between its receive interrupt and its task, and had not taken the previous one yet |
| `BAD CRC` | Only with `--bad-crc` |

The controller keeps 768 bytes of frames (about 30 sensor frames) between polls; frames
that do not fit are reported as dropped.

## Adding a sniffer

1. In the firmware: a capture behind its own MSP command and its own `USE_..._SNIFFER`
   option, off until polled and stopping on its own when the polls stop (see
   `drivers/fbus_sniffer.c`, `drivers/crsf_sniffer.c`).
2. Here: a module in `sniffers/` with `NAME`, `COMMAND`, `add_arguments()`,
   `request_payload()`, `parse_reply()` and `format_frame()` (see `sniffers/fbus.py`), added to
   `SNIFFERS` in `sniffers/__init__.py`. `sniff.py` then offers it as a subcommand.
3. A row in the table at the top of this file.
