# Reversing workflow

Three passes, in this order. Each pass ends with `just ci` showing a
clean diff. Don't move to the next pass until the current one
round-trips.

## Pass 0 — Bootstrap

The goal of pass 0 is to establish a *byte-exact round-trip pipeline*
before you change anything. If you can't reproduce the original tape
file byte-for-byte from a freshly disassembled source, you have no
ground truth to verify your edits against.

### Steps

1. Drop the original file into `tape/<NAME>.<ext>`. Don't modify it.

2. Edit `Justfile` to set `NAME` and `EXT` to match.

3. Strip the tape envelope:

   ```bash
   just initial
   ```

   This calls `tobin.py` to strip the `E6` sync, the 4-byte
   `start_hi start_lo end_hi end_lo` header, and the 3-byte
   `E6 cs_hi cs_lo` trailer. The result is `<NAME>.bin` containing
   only the payload — exactly what the program looks like loaded
   into RAM at its `org` address.

4. Read the load address from the file header (printed by
   `tobin.py`). Update the `org` literal in the `disasm` recipe
   if needed.

5. Run the linear disassembler:

   ```bash
   just disasm
   ```

   This produces `<NAME>.asm` — a linear pass over every byte,
   interpreting each as the start of an instruction. It will be
   wrong about any byte that's actually data, but `disasm.py` is
   careful to emit `loc_XXXX` references only for addresses that
   land on instruction boundaries, so the output always assembles.

6. Verify the round-trip:

   ```bash
   just ci
   ```

   This assembles `<NAME>.asm` with `bunx asm8080`, then runs
   `xxd | diff` against the original tape. **Empty diff is green.**
   If the diff is non-empty, you have a tape-format quirk to deal
   with before any reversing — see [common-pitfalls.md](common-pitfalls.md).

   The most common quirk is an off-by-2 `end_addr` in the tape
   header: the original encoder wrote `end = last_byte - 2` but
   appended the full payload anyway, leaving 2 trailing zero bytes
   between the payload and the trailer. The `Justfile` template
   handles this by passing `--trailer-padding` to `asm8080`; you
   may need to trim the asm by 2 bytes so `asm8080` computes the
   same `end_addr` as the original. Details in
   [references/tape.md](../references/tape.md).

### Success criterion for pass 0

`just ci` shows an empty diff. Commit at this point. Every
subsequent edit either keeps the diff empty or is reverted.

## Pass 1 — Code / data split

Linear disassembly assumes every byte is the start of an instruction.
That is wrong for tables, strings, sprites, and BSS. The first pass
of *real* reversing is finding those regions and converting them to
`db` / `dw` / `ds`.

### How to find data regions

Three reliable signals — search the disasm output for these:

1. **`lxi h, <addr>`** (or `lxi d`, `lhld`, `shld`, `lda`, `sta`)
   where `<addr>` falls inside the program's own memory range
   (`org` ≤ `<addr>` < `org + size`). The bytes at `<addr>` are
   data, not code, almost always.

2. **Long runs of `nop`** in the disasm. These are zero-filled
   regions — BSS, padding, scratch space. Replace with `ds N`.

3. **Garbled sequences** like `mov a, b ; xra h ; mov a, b ; ...`
   that don't form sensible code. The linear disasm has desynced.
   Look at the surrounding `lxi` / `call` instructions to find the
   real boundary.

### Common data shapes

- **Word table** (16-bit pointers / addresses) — bytes look like
  ascending values with a constant stride. Encode as `dw` entries.
  The video-row LUT (25 × 2-byte addresses, stride 78) is the
  canonical example.
- **Byte table** — small array of constants. Encode as `db`. The
  4-byte 2x2 quadrant bitmask `01h, 02h, 10h, 04h` is the
  canonical example.
- **String** — bytes in 20h..7Fh range, often ending in `0Dh, 00h`
  (CR + null). Russian text uses 60h..7Fh; the bytes look like
  random Latin punctuation but render as Cyrillic on screen.
  Encode as `db 'text', 0Dh, 0`. See
  [references/video.md](../references/video.md).
- **Sprite** — typically `db width, height, <bitmap>`. Bitmap size
  is `ceil(width * height / 8)` bytes for full packing, or
  `ceil(width / 8) * height` if rows are byte-aligned. Look at
  the plot routine to know which.
- **Actor / state table** — fixed-stride records (8, 16, 20 bytes
  is typical) with a sentinel byte (`FFh` for end, `00h` for
  skipped slot) in the first byte of each record. Walked by code
  with `lxi d, <stride> ; dad d` between iterations.

### Variables hidden inside the code

Some programs reserve byte-slots inside otherwise-code regions:

- `lhld <addr>` / `shld <addr>` where the target is the immediate
  operand of a nearby `mvi` or `lxi` instruction = self-modifying
  code. Don't split the instruction; instead add a label *one
  byte before* the immediate and use `<label> + 1` in the `sta` /
  `lda`. This keeps the original instruction readable.

  ```asm
  tone_period:                  ; offset 31D0h
          mvi  b, 1Ch           ; period — self-modified at +1

  ; elsewhere:
          mvi  a, 30h
          sta  tone_period + 1  ; was: sta 31D1h
  ```

- A 2-byte slot just before a routine entry, used as static
  storage. Convert to `dw` with a `var_XXXX:` label. The value
  is often a pointer or LFSR seed.

### Order

Convert data regions in order from clearest to most ambiguous:

1. Trailing zero blocks (almost certainly BSS, just `ds N` them).
2. Tables referenced by `lxi h, <known_addr>` (the address of the
   table is right there in the code).
3. Strings referenced by `lxi h, ... ; call puts` (the next
   bytes are zero-terminated text).
4. Sprite blocks referenced by `lxi h, ... ; call <plot_routine>`.
5. Actor tables (look for the `lxi d, <stride> ; dad d` walker).
6. Whatever's left.

Run `just ci` after each block. If the diff goes red, it's almost
always because the new `db`/`dw` block produced a different number
of bytes than the original instructions it replaced.

### Success criterion for pass 1

The disassembly contains no obviously-garbled instruction sequences.
Every byte is either real code or a labelled data region. `just ci`
still empty.

## Pass 2 — Semantic labelling and annotation

Now the file is structurally correct but full of `loc_XXXX` labels.
This pass replaces them with names that encode what each routine
*does*, and adds comments where the *why* is non-obvious.

### Monitor ROM equates

Always add these at the top of the file:

```asm
        ; only the routines this program uses
putc            equ  0F809h
puts            equ  0F818h
scan_kbd        equ  0F81Bh
getc            equ  0F803h
inpblock        equ  0F824h
outblock        equ  0F827h
```

Then `sed -i '' 's/call 0F809h/call putc/g'` etc. The full table
is in [references/monitor-rom.md](../references/monitor-rom.md).

### Renaming `loc_XXXX`

**Don't try to rename every label.** A linear disasm produces two
kinds of `loc_XXXX:`:

1. **Procedure entry points** — addresses that callers `call` into.
   These deserve semantic names like `plot_quad`, `process_player`,
   `actor_step_ai`.
2. **Basic-block labels** — addresses that are only `jz`/`jnz`/`jc`
   targets *inside* a procedure. These are "label 17b inside
   `process_player`", not separately-meaningful work units. Leave
   them as `loc_XXXX:`.

Find the procedure entry points first:

```bash
# every loc_XXXX that's the target of a real `call`, ranked by callers
grep -oE 'call (loc_[0-9A-F]{4})' <NAME>.asm |
    awk '{print $2}' |
    sort | uniq -c | sort -rn
```

Rename each of those. A typical mid-size game has 15–25 entry
points and 80–150 internal labels; the ratio is roughly 1:5. After
the rename pass the source reads as pseudocode at the
`call`-statement level even though most of the line-level labels
are still `loc_XXXX:`.

For each renamed label, **preserve the original address in a
trailing comment**:

```asm
plot_quad:                              ; offset loc_3000
        push b
        ...
```

Update every reference too. The trailing-comment rule means a future
reader can always cross-reference back to the linear-disasm output
without having to recompute addresses.

Common roles to look for:

- **Sprite plotter** — uses the video-row LUT, walks bits MSB-first.
- **Tone / beep** — `EI`/`DI` toggling in a delay loop. The period
  byte is often self-modified.
- **Noise burst** — `EI`/`DI` driven by random thresholds (calls
  the RNG).
- **RNG** — `lhld <var> ; <feedback> ; shld <var>`, returns A.
- **Key poll / delay** — short loop calling `scan_kbd`.
- **Main / init** — usually at a separate `org` (often `3400h`,
  `4000h`) reached via `G` from the monitor. Calls a clear-screen
  + banner sequence then drops into the game loop.

### Annotations

Add comments only where the *why* is non-obvious. The disasm itself
already shows the *what*. Useful annotation patterns:

- **Char comments** on byte literals when the code is a printable
  char: `cpi 30h ; '0'` / `mvi a, '/'`.
- **Video address decode**: `lxi h, 77C2h ; row 3 col 8 (window
  top-left)`.
- **Self-mod context**: `sta tone_period + 1 ; immediate of the
  mvi b above`.
- **Russian-as-Latin strings** decoded on the side:
  `db 'pozdrawlq` s pobedoj`, 0  ; "ПОЗДРАВЛЯЮ С ПОБЕДОЙ"`.

Skip the obvious. `mov a, b ; comment: copy B into A` is noise.

### Naming variables: in-place labels vs equates

Two viable styles for naming the working variables you've identified:

**Equates at the top.** All vars listed in one place near the
header. Easy to scan; doesn't disturb existing data blocks. Useful
mid-session when you're still figuring out what each address does
and want to rename quickly.

```asm
player_x        equ  0AD4h
player_y        equ  0AD5h
score           equ  0AD9h
```

**Labels at the actual bytes.** The variable's address is wherever
it physically lives in the file, with its initial tape value
right next to it. Reading top-to-bottom shows both layout *and*
ROM-shipped values without an indirection.

```asm
player_x:                               ; live player position
        db   15h                        ; init 15h
player_y:
        db   08h                        ; init 08h
score:                                  ; treasures collected this run
        db   00h
```

In-place labels are stricter (you have to split existing data
blocks at the right addresses) but read better in the final
disassembly. **Switch to in-place labels in late Pass 2** once
you're confident about which addresses really are independent
variables and not just bytes inside a larger structure.

`name+offset` syntax is great for accessing the second byte of a
word var or the second field of a struct: `lda level_ptr+1`,
`lhld actor0+2`. Use it instead of bare numeric addresses for
those — the relationship to the named base stays visible.

### Success criterion for pass 2

A reader who knows i8080 but has never seen this program can read
the source top-to-bottom and understand it. `just ci` still empty.

## What you have at the end

A `.asm` file that:

1. Assembles to a byte-exact reproduction of the original tape.
2. Has every byte classified as code or labelled data.
3. Names every routine and every cross-routine variable.
4. Is small enough for a human to read and modify.

You can then use it as the basis for:

- A port (re-assemble for a different load address).
- A modification (change levels, sprites, behaviour).
- Documentation of a historic program for archive purposes.
