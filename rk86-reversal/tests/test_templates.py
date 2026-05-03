#!/usr/bin/env python3
"""Self-contained regression test for disasm.py and tobin.py.

Builds a 13-byte 'hello' program in memory, wraps it in each tape
format (.rk, .rkr, .pki, .gam), and verifies:

  1. tobin.py extracts the payload byte-for-byte for every format.
  2. tobin.py rejects malformed input.
  3. disasm.py decodes the payload to the expected instruction
     sequence (and emits a valid loc_XXXX label for the in-range
     branch target).
  4. The off-by-2 end_addr quirk is handled: tobin.py returns the
     full on-disk payload (2 bytes longer than the header declares)
     so subsequent assembly can reproduce the original via
     --trailer-padding.

Run: python3 tests/test_templates.py
Exits 0 on success, non-zero on the first failed assertion.
"""

from __future__ import annotations

import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"

# Hello program at org 3000h:
#   3000: 21 09 30        lxi  h, 3009h
#   3003: CD 18 F8        call 0F818h    ; puts
#   3006: C3 6C F8        jmp  0F86Ch    ; monitor prompt
#   3009: 68 69 0D 00     db   'hi', 0Dh, 0
ORG = 0x3000
PAYLOAD = bytes([
    0x21, 0x09, 0x30,
    0xCD, 0x18, 0xF8,
    0xC3, 0x6C, 0xF8,
    0x68, 0x69, 0x0D, 0x00,
])
END = ORG + len(PAYLOAD) - 1  # inclusive last-byte address


def rk86_checksum(buf: bytes) -> int:
    """Per references/tape.md — last byte folds into low byte only."""
    s = 0
    for b in buf[:-1]:
        s = (s + b + (b << 8)) & 0xFFFF
    s = (s & 0xFF00) | ((s + buf[-1]) & 0x00FF)
    return s


def envelope(ext: str, payload: bytes, start: int, end: int,
             pad: int = 0) -> bytes:
    """Build a tape file. `pad` zeros trailing zero bytes between
    the payload and the trailer (off-by-N encoder quirk)."""
    header = bytes([
        (start >> 8) & 0xFF, start & 0xFF,
        (end >> 8) & 0xFF, end & 0xFF,
    ])
    sum_buf = payload[: end - start + 1]
    cs = rk86_checksum(sum_buf)
    trailer = bytes([0xE6, (cs >> 8) & 0xFF, cs & 0xFF])
    body = header + payload + (b"\x00" * pad) + trailer
    if ext in (".pki", ".gam"):
        return b"\xE6" + body
    if ext in (".rk", ".rkr"):
        return body
    raise ValueError(f"unknown ext {ext!r}")


def run(*args: str) -> str:
    proc = subprocess.run(
        [sys.executable, *args], capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"{args!r} failed (rc={proc.returncode}):\n"
            f"--- stdout ---\n{proc.stdout}\n"
            f"--- stderr ---\n{proc.stderr}"
        )
    return proc.stdout


def fail_run(*args: str) -> str:
    proc = subprocess.run(
        [sys.executable, *args], capture_output=True, text=True, check=False
    )
    if proc.returncode == 0:
        raise AssertionError(
            f"{args!r} unexpectedly succeeded:\n{proc.stdout}"
        )
    return proc.stderr


def test_tobin_all_formats(tmp: pathlib.Path) -> None:
    for ext in (".rk", ".rkr", ".pki", ".gam"):
        tape = tmp / f"hello{ext}"
        tape.write_bytes(envelope(ext, PAYLOAD, ORG, END))
        run(str(TEMPLATES / "tobin.py"), str(tape))
        bin_path = tape.with_suffix(".bin")
        got = bin_path.read_bytes()
        assert got == PAYLOAD, (
            f"{ext}: payload mismatch — expected {PAYLOAD.hex()}, "
            f"got {got.hex()}"
        )
        bin_path.unlink()


def test_tobin_rejects_bad_input(tmp: pathlib.Path) -> None:
    # .gam without leading E6.
    bad = tmp / "no_sync.gam"
    bad.write_bytes(b"\x30\x00\x30\x0C" + PAYLOAD + b"\xE6\x00\x00")
    err = fail_run(str(TEMPLATES / "tobin.py"), str(bad))
    assert "E6" in err, f"expected E6 mention in error, got: {err}"

    # Truncated file.
    short = tmp / "short.gam"
    short.write_bytes(b"\xE6\x30\x00")
    fail_run(str(TEMPLATES / "tobin.py"), str(short))

    # Unknown extension.
    weird = tmp / "weird.xyz"
    weird.write_bytes(b"\x30\x00\x30\x00")
    fail_run(str(TEMPLATES / "tobin.py"), str(weird))


def test_tobin_off_by_2_quirk(tmp: pathlib.Path) -> None:
    """Header declares end-2 but the payload is appended in full
    plus 2 trailing zeros. tobin.py must return the full on-disk
    payload (13 bytes), not just the declared 11."""
    tape = tmp / "quirky.gam"
    tape.write_bytes(envelope(".gam", PAYLOAD, ORG, END - 2, pad=2))
    run(str(TEMPLATES / "tobin.py"), str(tape))
    got = tape.with_suffix(".bin").read_bytes()
    expected = PAYLOAD + b"\x00\x00"
    assert got == expected, (
        f"off-by-2: expected {expected.hex()}, got {got.hex()}"
    )


def test_disasm_decodes_hello(tmp: pathlib.Path) -> None:
    bin_path = tmp / "hello.bin"
    bin_path.write_bytes(PAYLOAD)
    out = run(str(TEMPLATES / "disasm.py"), str(bin_path), hex(ORG))

    # `lxi h, ...` data targets are NOT converted to loc_ labels —
    # only branches are (jmp/call/conditional). So the immediate
    # 3009h stays as raw hex.
    required = [
        "org  3000h",
        "lxi  h, 3009h",
        "call 0F818h",
        "jmp  0F86Ch",
    ]
    for needle in required:
        assert needle in out, (
            f"disasm output missing {needle!r}\n--- output ---\n{out}"
        )


def test_disasm_emits_label_for_branch(tmp: pathlib.Path) -> None:
    # Tiny program with an in-range call: ensures loc_XXXX gets
    # emitted both at the definition and the reference site, and
    # *only* when the target lands on an instruction boundary.
    #   3000: CD 06 30      call 3006h        → loc_3006
    #   3003: C3 6C F8      jmp  0F86Ch
    #   3006: C9            ret
    prog = bytes([0xCD, 0x06, 0x30, 0xC3, 0x6C, 0xF8, 0xC9])
    bin_path = tmp / "branchy.bin"
    bin_path.write_bytes(prog)
    out = run(str(TEMPLATES / "disasm.py"), str(bin_path), hex(ORG))
    assert "call loc_3006" in out, f"expected branch label ref:\n{out}"
    assert "loc_3006:" in out, f"expected branch label def:\n{out}"

    # All referenced loc_XXXX must have a definition (the
    # boundary-only invariant in disasm.py).
    refs = {tok.rstrip(",") for line in out.splitlines()
            for tok in line.split()
            if tok.startswith("loc_") and not tok.endswith(":")}
    defs = {line.rstrip(":") for line in out.splitlines()
            if line.startswith("loc_") and line.rstrip().endswith(":")}
    missing = refs - defs
    assert not missing, (
        f"loc_ refs without definitions: {missing}\n--- output ---\n{out}"
    )


def test_disasm_drops_mid_instruction_label(tmp: pathlib.Path) -> None:
    # Branch target lands mid-instruction → disasm.py must fall
    # back to raw hex so the output still assembles.
    #   3000: CD 02 30      call 3002h    ; mid-call target
    #   3003: C9            ret
    prog = bytes([0xCD, 0x02, 0x30, 0xC9])
    bin_path = tmp / "desync.bin"
    bin_path.write_bytes(prog)
    out = run(str(TEMPLATES / "disasm.py"), str(bin_path), hex(ORG))
    assert "loc_3002" not in out, (
        f"mid-instruction target should not produce a label:\n{out}"
    )
    assert "call 3002h" in out, (
        f"expected raw-hex fallback for desync target:\n{out}"
    )


def main() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        test_tobin_all_formats(tmp)
        test_tobin_rejects_bad_input(tmp)
        test_tobin_off_by_2_quirk(tmp)
        test_disasm_decodes_hello(tmp)
        test_disasm_emits_label_for_branch(tmp)
        test_disasm_drops_mid_instruction_label(tmp)
    print("ok")


if __name__ == "__main__":
    main()
