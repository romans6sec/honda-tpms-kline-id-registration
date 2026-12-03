# Honda TPMS K-line ID registration

How to register new TPMS sensor IDs on a Honda through the OBD2 port, using the K-line (pin 7). No CAN bus needed.
Research by Romans6 (romans6sec).

**Status:** worked on one car, a 2013 Honda Civic LX (US). Not tested on anything else. This writes to your car's TPMS control unit, so use it at your own risk.

## Summary
- **Problem:** new sensors were installed but never registered, so the car still stored the old sensor IDs and showed a signal failure on all four wheels (constant ding, blinking TPMS/info light).
- **Fix:** write the new sensors' IDs into the TPMS control unit over the K-line, using four commands described below.
- **Outcome:** after the write, an ignition off/on, and a short drive (the car reported all four sensors once it passed about 25 mph), the warning cleared.
- **What it took:** a USB KKL cable (10400 baud) and the four sensor IDs. No special voltage, no security seed/key, and no CAN.

## Why registration is needed
The IDs are fixed inside the sensors. Waking a sensor with an LF trigger tool only makes it transmit; it doesn't change what the control unit has stored. The control unit has to be told the new IDs through the OBD2 port.

## Talking to the unit (verified on the car)
- 10400 baud, 8N1, through a generic KKL USB cable. The cable echoes every byte you send, so you read your own frame back first.
- **Wake:** hold a break for about 70 ms, wait about 250 ms, then send `FE 04 92 6C`. The unit replies `0E 04 92 5C`.
- **Frame format:** `[header][total length][data...][checksum]`, where checksum = `(0x100 - sum of the preceding bytes) & 0xFF`. Our requests use header `A7`; the unit's replies use `07`.

### Read the stored IDs
`A7 06 00 <addr> 04 cs` returns `07 08 00 <4 ID bytes> cs`.

| Wheel | Address |
|---|---|
| RF | 0x30 |
| LF | 0x34 |
| RR | 0x38 |
| LR | 0x3C |

### Write new IDs (verified on the car)
1. Wake.
2. Start: `A7 04 64 F1`, reply `07 05 64 11 cs`. **This clears all four stored IDs**; they read back as `00000000`.
3. For each wheel: `A7 09 05 <code> <4 ID bytes> cs`, reply `07 06 05 11 <code> cs`.

| Wheel | Write code |
|---|---|
| RF | 0x81 |
| LF | 0x41 |
| LR | 0x11 |
| RR | 0x21 |

Example (RF, ID `1A2B3C4D`): `A7 09 05 81 1A 2B 3C 4D FC`.

**Write all four wheels in one session, after a single start.** A second start would wipe the wheels you already wrote.
The ID bytes go in the same order the unit returns them when you read. Afterwards, read the IDs back and check they match.

Status `11` was the only reply status we saw. The firmware these commands came from also treats `51` as accepted and `31` as "busy, try again"; we did not see those on the car.

## Getting the new sensors' IDs
The IDs to write have to come from the sensors themselves. Parked sensors stayed silent. We did not use an LF trigger; we listened while the vehicle was moving, and the sensors sent a signal about once a minute. We did not measure the speed at which they start transmitting. 25 mph is just when the car reported them after registration.

- **Sensors:** OEM Honda, 315 MHz, FSK. They appear to be the TRW type (FCC ID GQ4-36T), but we didn't confirm that from the part itself.
- **HackRF One + `rtl_433`:** `rtl_433`'s Honda TRW decoder (protocol 381, in current master) decodes them. A live decode didn't work directly. What worked was saving the bursts, shifting and filtering them in numpy, decimating to 250 kS/s, then running `rtl_433 -r file -R 381`.
- **Flipper Zero:** the Flipper's normal Sub-GHz receive modes can't read this signal. A custom app, [romans6sec/flipper-honda-tpms](https://github.com/romans6sec/flipper-honda-tpms), can, on a stock Flipper with no add-on. It is only tested with this one sensor type on one 2013 Civic; don't expect it to read other cars' sensors.
- **Result:** the four sensors' IDs, one 8-hex-digit number each (for example `1A2B3C4D`; the examples in this repo are made up). We wrote them to the unit exactly as the decoders print them. The car accepted them and heard the sensors afterwards, so the byte order is right.

## Precautions
These are sensible habits, not findings. Nothing went wrong on our one car, so none of them were tested by making them fail.
- **Read first and save the IDs.** We read the four stored IDs before every write. If anything goes wrong you can write the old ones back.
- **Power.** Interrupting a memory write is a general risk, so don't start with a weak battery and don't unplug the cable mid-write. We did it with the ignition ON (position II), engine off, and a healthy battery. We did not try it with the engine running.
- **Read back after writing.** The script does this and reports whether all four match. Ours matched exactly.

## What we did not verify
- **Which sensor is on which wheel.** The unit accepted all four write codes, but we didn't check which physical wheel each code selects, and we assigned the new sensors to wheels arbitrarily. It made no difference on this car: the owner saw the dash give the same flashing warning for every case, with no indication of which tire (the 2013 Civic owner's manual describes only an indicator light, with no per-tire display; newer Hondas do name the tire). A scan tool that shows per-wheel readings or codes would list them under the positions we assigned, which may not match the physical wheels.
- **Other cars and units.** One vehicle only. The unit's type code (ECU ID, 5 bytes at address 0x70) was `11 00 01 00 03`. This identifies the kind of unit, not your car, and other Honda TPMS units may use a different one.
- **Waking sensors.** We did not investigate triggering sensors. We looked for it in the firmware below and found nothing; it is probably in a separate trigger tool. It isn't needed for registration.
- **CAN.** Honda's own diagnostic data also lists a separate CAN-based TPMS system. We didn't test CAN on the car, because K-line was enough.

## How the commands were found
They aren't in any capture. We reverse engineered the firmware of an ATEQ QuickSet TPMS tool (a PIC24H microcontroller), taken from the tool's updater program, and read the Honda sequence out of it. If you try something similar:
- The firmware image loads at address 0x2E00, not 0. With the wrong base address, pointers looked invalid and we wrongly concluded part of the firmware was missing.
- The firmware stores message fragments (like `64` and `05 81`), not whole frames. The tool adds the header, length and checksum when it sends, and appends the 4-byte ID from a separate routine, so searching the file for a whole frame finds nothing.
- Cross-checks: the frame rule (length and checksum) matched all 1,377 frames captured from the car, and the unit's type code matches Honda's own diagnostic database entry for this K-line TPMS unit.
- The firmware has twenty CAN programs, none for Honda.

The firmware itself is not redistributed here.

## Tools
`tools/honda_tpms_kline.py` (needs `pyserial`) has `read`, `start`, `register` (all four wheels in one session) and a single-wheel `write`. Anything that writes needs `--yes-write` and you typing `WRITE`. An offline test with no car: `python3 -I tools/honda_tpms_kline.py selftest`.

```
python3 tools/honda_tpms_kline.py read
python3 tools/honda_tpms_kline.py register --rf AAAAAAAA --lf BBBBBBBB --lr CCCCCCCC --rr DDDDDDDD --yes-write
```
Edit `PORT` at the top of the script if your cable isn't `/dev/ttyUSB0`.

**Note:** `register` automates the exact sequence we did by hand on the car (one start, four wheel frames). The script itself has only been tested offline against a fake unit, not on a vehicle.

## Safety
This writes to a vehicle control unit. There is no warranty (see LICENSE) and no responsibility for damage. Read first, save the original IDs, and don't try it on a car where a TPMS fault would be a problem.

## License
MIT. See `LICENSE`. The Flipper app mentioned above is a separate project under GPL-3.0-or-later.
