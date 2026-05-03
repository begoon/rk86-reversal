# Tape file formats

The RK86 stores programs on audio cassette using a self-clocking
2-edge-per-bit encoding. Modern archives keep these as `.rk` /
`.rkr` / `.pki` / `.gam` files — all four are the same logical
structure with minor wrapper differences.

## On-tape framing

Every bit is written as **two edges** on the tape output line. The
monitor emits the two edges roughly `1Dh` ticks apart for `0` bits
and with different spacing for `1` bits; the receiver times
edge-to-edge intervals and reconstructs the bit. Bytes are 8 bits
MSB-first.

A block on tape has this structure:

```text
[256 × 00h lead-in]  E6h  start_hi start_lo  end_hi end_lo
                     [payload bytes]
                     E6h  sum_hi sum_lo
```

The 256-byte lead-in lets the receiver lock onto the bit timing
before the first `E6h` sync appears.

Low-level constants:

| Value | Meaning                                     |
|-------|---------------------------------------------|
| E6h   | Sync byte — also a literal marker in files  |
| 2Ah   | Default read timing constant (≈591 µs/bit)  |
| 1Dh   | Default write timing constant (≈406 µs/bit) |

## File-on-disk formats

Address fields are **big-endian** (high byte first); `end_addr` is
the address of the **last** byte (inclusive, not one-past-the-end).
`payload` is `end_addr − start_addr + 1` bytes of raw i8080 code/data
— identical to what you'd get from `.bin`. `checksum` is the
monitor's `chksum` routine (F82Ah) run over `start_addr..end_addr`,
stored big-endian.

| Extension     | Layout                                                                 |
|---------------|------------------------------------------------------------------------|
| `.bin`        | Raw payload only, no header or trailer.                                |
| `.rk`, `.rkr` | `start_hi start_lo end_hi end_lo` ‖ `payload` ‖ `E6 sum_hi sum_lo`     |
| `.pki`, `.gam`| `E6 start_hi start_lo end_hi end_lo` ‖ `payload` ‖ `E6 sum_hi sum_lo`  |

`.pki` / `.gam` and `.rk` / `.rkr` differ only in the leading sync
byte: `.pki` / `.gam` repeat the `E6h` sync byte before the address
header, `.rk` / `.rkr` omit it. The trailing `E6 sum_hi sum_lo` is
the same in both.

Examples — a 3-byte payload `21 00 00` (`lxi h, 0`) at address
3000h, checksum `0021h`:

```text
.bin   21 00 00
.rk    30 00 30 02 | 21 00 00 | E6 00 21
.pki   E6 30 00 30 02 | 21 00 00 | E6 00 21
```

The asm8080 assembler produces these formats with `--format
{bin,rk,rkr,pki,gam}`.

## Checksum algorithm

**Not** a plain 16-bit sum. For a buffer of `N` bytes
`v[0..N-1]`:

```text
sum = 0
for i in 0..N-2:                       # every byte EXCEPT the last
    sum = (sum + v[i] + (v[i] << 8)) & 0xFFFF
# final byte folds into the low half only:
sum = (sum & 0xFF00) | ((sum + v[N-1]) & 0x00FF)
```

Equivalently: maintain two bytes `(hi, lo)`. For every byte except
the last, `lo += v[i]` and `hi += v[i] + carry_from_lo`. For the
last byte, only `lo` is updated, discarding any carry. This quirk
(last byte treated specially, checksum NOT a commutative sum) is
what makes the RK86 checksum distinguishable from a naive
accumulator when reversing.

Python implementation (matches monitor exactly):

```python
def rk86_checksum(buf: bytes) -> int:
    s = 0
    for b in buf[:-1]:
        s = (s + b + (b << 8)) & 0xFFFF
    s = (s & 0xFF00) | ((s + buf[-1]) & 0x00FF)
    return s
```

## Encoder quirks

### End-address off by 2

Some original tape encoders wrote `end_addr = last_byte_addr - 2`
in the header but appended the full payload anyway, leaving 2 zero
bytes between the payload and the trailer. The checksum is computed
over `start_addr..end_addr` (i.e. 2 bytes shorter than the actual
payload), so the recorded checksum looks correct only because the
trailing 2 bytes happen to be zero.

When this happens, `tobin.py` from the templates extracts all
payload bytes (not just the `end_addr - start_addr + 1` declared
ones) — so your `.bin` is 2 bytes longer than the header would
suggest.

To round-trip, use `--trailer-padding`:

```text
bunx asm8080 --split -l --trailer-padding --format gam <NAME>.asm
```

This makes `asm8080` write 2 zero bytes between the payload and
the trailer, reproducing the original quirk. You may need to trim
your `.asm` so it ends at `end_addr` from the original header
(not at the actual last payload byte).

### Detecting which encoder

Heuristic: if `(file_size - 5_or_4_header - 3_trailer) >
(end_addr - start_addr + 1)`, you have an off-by-N tape. Almost
always N=2 in practice.

## Tape I/O API

Programs almost always go through the monitor:

```asm
        ; write block:
        lxi  h, start_addr
        lxi  d, end_addr
        call 0F827h             ; outblock — writes; BC=checksum

        ; read block:
        lxi  h, 0               ; 0 = use header's start_addr
        call 0F824h             ; inpblock — reads; CY set on error
```

`inpblock` with `HL = 0` honours the header's `start_addr`. With
`HL = offset`, it loads at `start_addr + offset`. Useful for
loading multiple files into different RAM regions.

## Sound through the tape PPI

The RK86 has no dedicated sound chip — the speaker is wired to
**Port C bit 3** of the tape PPI (A002h). Tone is produced by
toggling that bit at the desired audio frequency. Most programs
don't toggle the PPI directly; they rely on the emulator's
detection of `EI` / `DI` instruction toggles and synthesise a
square-wave tone whose frequency is `1.78 MHz / (ticks_between_toggles
× 2)`.

`putc 07h` ("beep") is a short tone produced this way; games drive
their own sound by timed `EI` / `DI` or bit-3 toggles in a delay
loop.
