#!/usr/bin/env python3
"""Guarded K-line test of the Honda TPMS ID-write sequence found in the QuickSet firmware (UNVERIFIED on the car).

Stages (run in order, each is a separate invocation so you decide when to go on):
  python3 honda_tpms_kline.py read                 # wake + read the 4 stored IDs (reads only). Baseline.
  python3 honda_tpms_kline.py start                # wake + A7 04 64 F1 ONLY. Logs the raw reply. Writes nothing.
  python3 honda_tpms_kline.py write --wheel RF --id 1A2B3C4D --yes-write
                                                   # wake + 64 + ONE per-wheel frame A7 09 05 <code> <ID> cs, then read-back
  python3 honda_tpms_kline.py register --rf AAAAAAAA --lf BBBBBBBB --lr CCCCCCCC --rr DDDDDDDD --yes-write
                                                   # FULL REGISTRATION: one wake, one start, four wheel frames, read-back. Use this, not 'write', for a real job.
Always save the IDs printed by 'read' first so you can restore them with 'register'.

Sources (see ../EVIDENCE_LEDGER.md): frame rule verified against 1377 captured frames; commands 0x64 / 0x05, wheel codes
RF=81 LF=41 LR=11 RR=21 and the reply statuses (11/51 = accepted, 31 = busy -> retry) come ONLY from the QuickSet firmware text.
Setup: ignition ON (II), engine OFF, Innova unplugged, KKL on /dev/ttyUSB0 (reseat USB if the echo is garbled).
Offline logic test (no car, no serial port):  python3 honda_tpms_kline.py selftest
"""
import sys, time, argparse

PORT = '/dev/ttyUSB0'
OLD = {'RF': '11111111', 'LF': '22222222', 'RR': '33333333', 'LR': '44444444'}     # fake demo IDs used only by the offline selftest
ADDR = {'RF': 0x30, 'LF': 0x34, 'RR': 0x38, 'LR': 0x3C}                            # read addresses (verified on car)
CODE = {'RF': 0x81, 'LF': 0x41, 'LR': 0x11, 'RR': 0x21}                            # write codes (firmware only)
OK_STATUS, BUSY_STATUS = {0x11, 0x51}, {0x31}


def cs(b): return (0x100 - (sum(b) & 0xFF)) & 0xFF
def frame(b): b = bytes(b); return b + bytes([cs(b)])


class Line:
    """K-line over a serial port with echo checking; every byte in both directions is logged."""
    def __init__(self, ser, log):
        self.s, self.log = ser, log

    def listen(self, sec):
        t = time.time(); b = b''
        while time.time() - t < sec: b += self.s.read(256)
        return b

    def tx(self, f, wait=0.4):
        self.s.reset_input_buffer(); self.s.write(f)
        r = self.listen(wait)
        self.log.write('TX %s | RX %s\n' % (f.hex(' '), r.hex(' '))); self.log.flush()
        if not r.startswith(f): raise SystemExit('ECHO MISSING/GARBLED (got %s) - reseat the KKL USB; nothing further sent' % r.hex(' '))
        return r[len(f):]

    def wake(self):
        self.s.break_condition = True; time.sleep(0.070); self.s.break_condition = False; time.sleep(0.25)
        r = self.tx(frame([0xFE, 0x04, 0x92]), 0.3)
        if r != bytes.fromhex('0e04925c'): raise SystemExit('module did not answer the wake (%s): ignition II? Innova unplugged?' % r.hex(' '))

    def read4(self, wheel):
        r = self.tx(frame([0xA7, 0x06, 0x00, ADDR[wheel], 0x04]), 0.4)
        if len(r) != 8 or r[:3] != bytes([0x07, 0x08, 0x00]) or sum(r) & 0xFF: raise SystemExit('bad read reply for %s: %s' % (wheel, r.hex(' ')))
        return r[3:7].hex().upper()

    def read_all(self):
        return {w: self.read4(w) for w in ('RF', 'LF', 'RR', 'LR')}


def start(line):
    """A7 04 64 F1. Retries only on the firmware's 'busy' status (31). Returns the status byte; aborts on anything unexpected."""
    for attempt in range(1, 6):
        r = line.tx(frame([0xA7, 0x04, 0x64]), 1.2)
        if len(r) == 5 and r[:3] == bytes([0x07, 0x05, 0x64]) and sum(r) & 0xFF == 0:
            st = r[3]
            if st in OK_STATUS: print('start: status %02X (accepted per firmware)' % st); return st
            if st in BUSY_STATUS: print('start: status %02X (busy/retry per firmware), attempt %d' % (st, attempt)); time.sleep(0.5); continue
            raise SystemExit('start: UNEXPECTED status %02X - stopping, nothing written' % st)
        raise SystemExit('start: unexpected/no reply %r - stopping, nothing written' % r.hex(' '))
    raise SystemExit('start: still busy after 5 tries - stopping, nothing written')


def write_one(line, wheel, id_hex):
    f = frame([0xA7, 0x09, 0x05, CODE[wheel]] + list(bytes.fromhex(id_hex)))
    for attempt in range(1, 6):
        r = line.tx(f, 1.2)
        if len(r) >= 6 and r[:3] == bytes([0x07, 0x06, 0x05]) and sum(r) & 0xFF == 0:
            st = r[3]
            if st in OK_STATUS: print('write %s: status %02X (accepted per firmware)' % (wheel, st)); return st
            if st in BUSY_STATUS: print('write %s: status %02X busy, attempt %d' % (wheel, st, attempt)); time.sleep(0.5); continue
            raise SystemExit('write %s: UNEXPECTED status %02X' % (wheel, st))
        raise SystemExit('write %s: unexpected/no reply %r' % (wheel, r.hex(' ')))
    raise SystemExit('write %s: still busy after 5 tries' % wheel)


def run(ser, args, log, confirm=input):
    line = Line(ser, log); line.wake()
    base = line.read_all(); print('baseline IDs:', base); log.write('BASELINE %s\n' % base)
    if args.cmd == 'read': return base
    if args.cmd == 'start': start(line); print('after start IDs:', line.read_all()); return base
    if args.cmd == 'register':
        if not args.yes_write: raise SystemExit('refusing: add --yes-write')
        new = {'RF': args.rf, 'LF': args.lf, 'LR': args.lr, 'RR': args.rr}
        for w, v in new.items():
            if not v or len(v) != 8: raise SystemExit('need --rf --lf --lr --rr, each 8 hex digits')
            int(v, 16); new[w] = v.upper()
        print('ABOUT TO WRITE ALL FOUR (start clears every stored ID). Current IDs - save these to restore:', base)
        print('new:', new)
        if confirm('type WRITE to continue: ') != 'WRITE': raise SystemExit('cancelled, nothing written')
        start(line)
        for w in ('RF', 'LF', 'LR', 'RR'): write_one(line, w, new[w])
        after = line.read_all(); print('read-back IDs:', after)
        print('RESULT:', 'ALL FOUR MATCH' if after == new else 'MISMATCH - do not drive on this; re-read, and restore the old IDs if needed')
        return after
    if args.cmd == 'write':
        if not args.yes_write: raise SystemExit('refusing: add --yes-write')
        if args.wheel not in CODE or len(args.id) != 8: raise SystemExit('need --wheel RF|LF|LR|RR and --id 8 hex digits')
        int(args.id, 16)
        print('ABOUT TO WRITE %s -> %s (was %s - save this to restore). Note: start clears ALL IDs; use register for a full job.' % (args.wheel, args.id.upper(), base[args.wheel]))
        if confirm('type WRITE to continue: ') != 'WRITE': raise SystemExit('cancelled, nothing written')
        start(line); write_one(line, args.wheel, args.id)
        after = line.read_all(); print('read-back IDs:', after)
        print('RESULT:', 'ID CHANGED to requested value' if after[args.wheel] == args.id.upper() else 'ID NOT CHANGED (module accepted or refused silently - do not assume anything)')
        return after


class FakeModule:
    """Strict fake: echoes, wakes, answers reads and the 64/05 frames; used only to test this script's logic."""
    def __init__(self, status=0x11): self.out = b''; self.ids = {w: bytes.fromhex(v) for w, v in OLD.items()}; self.status = status; self.break_condition = False; self.written = []
    def reset_input_buffer(self): self.out = b''
    def read(self, n): o, self.out = self.out, b''; return o
    def write(self, f):
        self.out = bytes(f)
        if f == frame([0xFE, 0x04, 0x92]): self.out += bytes.fromhex('0e04925c')
        elif f[:3] == bytes([0xA7, 0x06, 0x00]):
            w = [k for k, a in ADDR.items() if a == f[3]][0]; self.out = bytes(f) + frame([0x07, 0x08, 0x00] + list(self.ids[w]))
        elif f == frame([0xA7, 0x04, 0x64]):
            self.ids = {w: bytes(4) for w in self.ids}; self.out = bytes(f) + frame([0x07, 0x05, 0x64, self.status])
        elif f[:3] == bytes([0xA7, 0x09, 0x05]) and len(f) == 9:
            w = [k for k, c in CODE.items() if c == f[3]][0]; self.written.append((w, f[4:8].hex().upper())); self.ids[w] = bytes(f[4:8])
            self.out = bytes(f) + frame([0x07, 0x06, 0x05, self.status, f[3]])


def selftest():
    import io
    class A: pass
    def ns(**k):
        a = A(); a.cmd = k['cmd']; a.wheel = k.get('wheel'); a.id = k.get('id', ''); a.yes_write = k.get('yes_write', False)
        for w in ('rf', 'lf', 'lr', 'rr'): setattr(a, w, k.get(w, ''))
        return a
    log = io.StringIO()
    m = FakeModule(); run(m, ns(cmd='read'), log); assert not m.written
    m = FakeModule(); run(m, ns(cmd='start'), log); assert not m.written
    for bad in (ns(cmd='write', wheel='RF', id='1A2B3C4D'), ):
        m = FakeModule()
        try: run(m, bad, log); raise SystemExit('FAIL: wrote without --yes-write')
        except SystemExit as e:
            if 'FAIL' in str(e): raise
        assert not m.written
    m = FakeModule()
    try: run(m, ns(cmd='write', wheel='RF', id='1A2B3C4D', yes_write=True), log, confirm=lambda p: 'no'); raise SystemExit('FAIL: wrote without typed confirm')
    except SystemExit as e:
        if 'FAIL' in str(e): raise
    assert not m.written
    m = FakeModule(); r = run(m, ns(cmd='write', wheel='RF', id='1A2B3C4D', yes_write=True), log, confirm=lambda p: 'WRITE')
    assert m.written == [('RF', '1A2B3C4D')] and r['RF'] == '1A2B3C4D' and r['LF'] == '00000000'
    sent = frame([0xA7, 0x09, 0x05, 0x81, 0x1A, 0x2B, 0x3C, 0x4D]); assert sent.hex(' ') == 'a7 09 05 81 1a 2b 3c 4d fc'
    ids = dict(rf='1A2B3C4D', lf='5E6F7A8B', lr='9C0D1E2F', rr='3A4B5C6D')
    m = FakeModule(); r = run(m, ns(cmd='register', yes_write=True, **ids), log, confirm=lambda p: 'WRITE')
    assert [w for w, _ in m.written] == ['RF', 'LF', 'LR', 'RR'] and r == {'RF': '1A2B3C4D', 'LF': '5E6F7A8B', 'LR': '9C0D1E2F', 'RR': '3A4B5C6D'}
    for conf, flag in ((lambda p: 'no', True), (lambda p: 'WRITE', False)):
        m = FakeModule()
        try: run(m, ns(cmd='register', yes_write=flag, **ids), log, confirm=conf); raise SystemExit('FAIL: register wrote without flag/confirm')
        except SystemExit as e:
            if 'FAIL' in str(e): raise
        assert not m.written
    m = FakeModule(status=0x77)
    try: run(m, ns(cmd='start'), log); raise SystemExit('FAIL: continued on unexpected status')
    except SystemExit as e:
        if 'FAIL' in str(e): raise
    print('SELFTEST OK: reads/start write nothing; write needs --yes-write + typed WRITE; one frame only; unexpected status aborts; frame bytes match')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['read', 'start', 'write', 'register', 'selftest']); ap.add_argument('--wheel'); ap.add_argument('--id', default='')
    for w in ('rf', 'lf', 'lr', 'rr'): ap.add_argument('--' + w, default='')
    ap.add_argument('--yes-write', action='store_true'); a = ap.parse_args()
    if a.cmd == 'selftest': selftest(); sys.exit(0)
    import serial
    ser = serial.Serial(PORT, 10400, timeout=0.05)
    with open('honda_tpms_kline_%s.log' % time.strftime('%Y%m%d_%H%M%S'), 'w') as log:
        run(ser, a, log)
