# Evidence: what was verified and how

**Verified on the car (2013 Honda Civic LX):**
- Wake `FE 04 92 6C` -> `0E 04 92 5C`; reads of IDs at 0x30/0x34/0x38/0x3C; checksum/length rule matched all 1,377 captured frames.
- `A7 04 64 F1` -> `07 05 64 11`; this cleared all four stored IDs.
- `A7 09 05 <code> <ID> cs` for codes 81/41/11/21 -> status `11`; read-back matched all four IDs.
- IDs persisted across an ignition cycle. After driving to ~25 mph the car heard all four sensors and the warning cleared.

**Firmware-derived, not independently verified:**
- Status `51` accepted, `31` busy/retry (only `11` was seen).
- Which physical wheel each write code selects.
- Behaviour on other models, other TPMS units, or the CAN TPMS (address 0x26 in Honda's HDS data), which was not tested.

**Retracted along the way:** an early reading of the firmware used the wrong load address (the image loads at 0x2E00), which led to false claims that code was missing. Everything above was re-checked after that correction, and the car test is what settled it.
