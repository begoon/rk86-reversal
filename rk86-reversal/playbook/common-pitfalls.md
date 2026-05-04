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

## End-address off-by-N in tape headers

Some original tape encoders wrote the `end_addr` field in the tape
header as `last_byte - N` while still writing the full payload —
leaving N zero (or near-zero) bytes between the payload and the
trailer. **N=2 is the most common case but N=1 occurs in the wild
too**, and the trick to fixing it is the same.

### Symptoms

After a successful baseline disassembly, `just ci` shows a small
diff at the end of the file:

```text
< 00000500: 0000 0000 0000 0000 e666 cf
---
> 00000500: 0000 0000 0000 0000 0000 e666 cf
```

The original (`<`) has 8 zero bytes before the trailer; your
reproduction (`>`) has 10 (or 9 for N=1). Plus a 1-byte diff at file
offset 4 (the `end_addr` low byte).

### Find N

`tobin.py` prints it. If the actual payload exceeds the declared
payload, its output includes:

```text
off-by-2 encoder quirk detected: actual payload is 2 byte(s) longer
than declared.
  set PAD := "2" in your Justfile and trim the asm so its last byte
  sits at end_addr.
```

Use that N. (Manual derivation if you ever need it: `N = file_size
− header_size − 3 (trailer) − (end_addr − start_addr + 1)`, where
`header_size` is **4** for `.rk` / `.rkr` and **5** for `.pki` /
`.gam`.)

### How to fix

Trim your asm so it ends N bytes earlier than the linear disasm
suggested (drop the last N `nop`s, or use `org` arithmetic so the
last `db`/`dw` ends at `end_addr` from the original header).

Then pass the explicit count to `--trailer-padding`:

```text
bunx asm8080 --split -l --trailer-padding 2 --format gam <NAME>.asm
bunx asm8080 --split -l --trailer-padding 1 --format rk  <NAME>.asm
```

`--trailer-padding` defaults to **2** when given no number, so an
off-by-1 tape with the bare flag will *still* round-trip wrong (one
byte off in the trailer area). Always set the count explicitly once
you know it.

The `Justfile` template defaults to `--trailer-padding 2`; edit it
to match if your tape is off-by-1 (or off-by-N for any other N).

### Why bother

Round-trip verification is the safety net — if you skip it because
of a "harmless" few-byte mismatch, you can't tell when a real edit
breaks something. Always reproduce the original exactly.

## Disasm-artifact labels inside data regions

When a data region (level data, sprite block, string table) gets
fed to the linear disassembler, every 16-bit immediate that happens
to land on an instruction boundary will produce a `loc_XXXX:` label
plus references to it — even though neither the address nor the
references are real code. They look indistinguishable from real
labels in the output.

If you hand the wrong data block to `db` and accidentally include
one of these synthetic labels' address, the round-trip will silently
fail.

### Test: is this label real?

> A `loc_XXXX:` is real iff at least one reference to it lives in a
> region you've already classified as code.

Concretely, after Pass 1 starts and you have *some* code regions
confirmed:

```bash
# is loc_0E8C real?  (where 607 is the first known-data line)
awk 'NR < 607 && /loc_0E8C/' <NAME>.asm
# empty output → loc_0E8C is a disasm artifact; the address is data,
# not code. Any "definition" of it inside a data region can be
# safely absorbed into a db block.
```

Apply this to every label that looks suspicious before you start
moving bytes around. Once you re-emit the data region as `db`, the
artifact labels disappear entirely (no more references to them
anywhere) — that's the confirmation that you got the boundaries
right.

## Instruction ate the next routine's entry

A specific subcase of linear-disasm desync that's confusing because
the visible disasm looks *clean*, instruction-by-instruction: a
multi-byte instruction whose immediate's high byte is the **first
byte of the next real routine**.

### Symptom

A `call NNNNh` or `jmp NNNNh` to an address that has no
corresponding `loc_NNNNh:` label in the file, even though every
other call/jump in the file does. The decoder ate the entry byte as
part of the previous instruction's operand.

### Example (KLAD)

```asm
        ...
        nop                             ; 0x08BB
        lxi  b, 0F535h                  ; 0x08BC..0x08BE   ← eats 0x08BE
        push d                          ; 0x08BF
        ...
        ; meanwhile, callers do:
        call 08BEh                      ; jumps mid-instruction!
```

The bytes are `01 35 F5 D5`. The **real** code at `0x08BE` is `F5
D5 ...` = `push psw ; push d ; ...`. The disasm grabbed `01 35 F5`
as `lxi b, 0F535h`, so the `F5` opcode that should have started a
routine vanished into an immediate.

### Fix

Split the offending instruction into raw `db` bytes up to (but not
including) the call target, then add the missing label:

```asm
        ...
        db   01h, 35h                   ; was: lxi b, 0F535h
                                        ; (the F5 below is push psw,
                                        ; not part of an immediate)
loc_08BE:
        push psw
        push d
        ...
```

`just ci` should still be green after this: the bytes are
unchanged, you've only moved a label and broken one instruction
into its component bytes. If the byte count drifts, recount.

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
