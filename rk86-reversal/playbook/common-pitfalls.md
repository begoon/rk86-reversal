# Common pitfalls

The failure modes you'll hit. Most of them have been hit by every
prior reversing session; they're not your mistake, they're just how
the medium fights back.

## Linear-disassembly desync

The linear disassembler walks bytes left-to-right, treating each as
the start of an instruction. When it hits a *data* byte (sprite,
table, string), it interprets the byte as an opcode — and then eats
the next 1-2 bytes as the "operand". This shifts every subsequent
decode by 1 or 2 bytes until the shift accidentally re-syncs with a
real instruction boundary.

### Symptoms

- Sequences of nonsensical instructions like
  `mov a, b ; xra h ; mov a, b ; jm 4878h ; mov a, c ; sub m`
  with no apparent purpose.
- A `loc_XXXX` reference to an address that has no corresponding
  label definition. (`disasm.py` here detects this and falls back
  to a raw hex literal so the output still assembles, but the
  reference is meaningless.)
- A `jnz` / `jz` / `call` whose target lies in obvious data (a
  string, a table you've already identified).

### How to fix

1. Find the boundary where the desync starts. It's usually right
   after a `RET` or unconditional `JMP`.
2. Find the boundary where it re-syncs. Usually the next labelled
   `loc_XXXX:`.
3. Convert the bytes between those boundaries to `db` / `dw` /
   `ds` declarations.
4. Re-run `just ci`. The byte count must match.

## End-address off-by-2 in tape headers

Some original tape encoders wrote the `end_addr` field in the tape
header as `last_byte - 2` while still writing the full payload —
leaving 2 zero bytes between the payload and the trailer.

### Symptoms

After a successful baseline disassembly, `just ci` shows a 2-byte
diff at the end of the file:

```text
< 00000500: 0000 0000 0000 0000 e666 cf
---
> 00000500: 0000 0000 0000 0000 0000 e666 cf
```

The original (`<`) has 8 zero bytes before the trailer; your
reproduction (`>`) has 10. Plus a 1-byte diff at file offset 4 (the
`end_addr` low byte differs by 2).

### How to fix

Trim your asm so it ends 2 bytes earlier than the linear disasm
suggested (drop the last two `nop`s, or use `org` arithmetic so the
last `db`/`dw` ends at `end_addr` from the original header).

Then enable `--trailer-padding` in the asm8080 invocation:

```text
bunx asm8080 --split -l --trailer-padding --format gam <NAME>.asm
```

This makes `asm8080` write 2 zero bytes between the payload and the
trailer, reproducing the original encoder's quirk.

The Justfile template already has this enabled.

### Why bother

Round-trip verification is the safety net — if you skip it because
of a "harmless" 2-byte mismatch, you can't tell when a real edit
breaks something. Always reproduce the original exactly.

## Address vs file offset confusion

The program loads at `org N` (typically `3000h`, `3400h`, `4000h`).
The `.bin` file starts at file offset 0, which corresponds to
program address `N`. The `.gam` file has a 5-byte header offset on
top.

Conversion table for a program with `org 3000h`:

| What you have      | Convert to file offset |
|--------------------|------------------------|
| Program addr X     | `X - 0x3000`           |
| `.bin` file offset | itself                 |
| `.gam` file offset | `5 + (X - 0x3000)`     |

Nearly every "this byte doesn't look right" mystery during reversing
turns out to be a confusion between these three coordinate systems.
When in doubt, use the listing file (`<NAME>.lst`) — `asm8080`
emits it with `-l` and it shows program addresses on every line.

## Self-modifying code mistaken for data

A `mvi b, 1Ch` followed somewhere else by `sta 31D1h` looks like
random data in the linear disasm — until you notice that 31D1h is
the address of the immediate byte of the `mvi`. The instruction is
real code; the immediate is treated as a variable.

Don't split the instruction into raw `db`s. Add a label *one byte
before* the immediate:

```asm
tone_period:                    ; offset 31D0h
        mvi  b, 1Ch             ; default period — patched at +1
```

…and reference `tone_period + 1` in the `sta`:

```asm
        sta  tone_period + 1    ; was: sta 31D1h
```

This keeps the source readable.

## The "looks like a struct" trap

Hand-written 8080 code routinely organises data as fixed-stride
records and walks them with `dad d`. This produces code shaped like
struct field access, but it's not compiler output — it's just good
data design. Don't assume PL/M or C.

Indicators it's hand-written:
- Self-modifying immediates.
- Unusual stack tricks (`xthl`, `dcx sp ; dcx sp`, two-deep
  pushes that pop in reverse with `pop b ; pop b`).
- Inconsistent calling conventions across routines.
- No prologue/epilogue boilerplate.

## `ds` directive and the .bin vs envelope formats

When using `--format bin`, `asm8080` writes the entire address
space from address `0` to the program's end as a flat file —
zero-padded. This is not a bug, but it makes `xxd` on the `.bin`
unhelpful (huge file of zeros).

For round-trip verification, use the tape envelope format
(`--format rk` / `gam` / `pki`). That format only writes the
payload bytes from `org` to `end_addr`, plus the header/trailer.

## Sprite bitmap padding

Two conventions in the wild for sprite bitmap layout:

1. **Tightly packed bits**: `width * height` total bits, no
   padding between rows. Total bytes = `ceil(width * height / 8)`.
2. **Row-aligned bytes**: each row uses `ceil(width / 8)` bytes,
   independent of the next. Total bytes = `ceil(width / 8) *
   height`.

The plot routine tells you which. Look for `mvi h, 08h` followed
by per-pixel decrement of H — that's tight packing (H = bit
counter, reused across rows). If H is reset at row boundaries
(usually with a `jmp` back to the byte-load step at row-end), it's
row-aligned.

## `'character'` constants in asm8080

`asm8080` accepts `'X'` for a single-character constant. Strings
in `db` use `'...'` too:

```asm
        db   'hello, world', 0Dh, 0Ah, 0
```

But hex constants need a leading `0` if they start with a letter:

```asm
        db   0E0h, 0F8h, 0FFh   ; correct
        db   E0h, F8h, FFh      ; rejected — parsed as labels
```

The `disasm.py` template emits hex this way already. If you write
`db` lines by hand, watch for it.

## The mid-code data block (script_table-style)

Sometimes data sits *inside* the code region — a routine ends with
`ret`, then 20 bytes of state data, then the next routine. The
linear disasm will decode the data as instructions. Look for:

- `lhld` / `shld` / `lda` / `sta` to addresses in the program range
  that don't already have labels.
- A `lxi h, <addr>` pointing into the supposed-code region.

These are reliable markers that what looks like code at `<addr>` is
data — possibly state used by the script engine.

## When a diff *is* expected

Almost never. The exceptions:

- **Original tape has a CRC error / header bug.** Verify the
  original loads on a real RK86 or in an emulator before assuming
  the disassembly is wrong. Some tapes in archives have bit-rot.
- **Original was written by an off-by-2 encoder** (see above) —
  use `--trailer-padding` to match.
- **You explicitly want to fix a bug.** That's a deliberate diff;
  document it in the `.asm` and check the new build runs correctly
  in an emulator.

In every other case, an unexpected diff means you broke something.
Bisect your edits and find the one responsible.
