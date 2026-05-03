# Worked example: ПВО (1987)

A real session that took `tape/PVO.GAM` (1291 bytes, an 8080 anti-air
defence game) from raw bytes to a fully labelled, round-trip-clean
source. Used as the proving ground for this skill's templates.

## The starting point

```text
$ ls
tape/PVO.GAM    disasm.py    tobin.py    Justfile    RK86.md
```

`PVO.GAM` is 1291 bytes. Header (after the `E6` sync) says
`start=3000h, end=3500h`. Trailer is `E6 66 CF` (checksum
`66CFh`).

## Pass 0 — Bootstrap

```text
$ just initial
3000-3502  1283 bytes
$ just disasm
$ just ci
```

First run of `just ci` failed with:

```text
PVO.asm:118:9: error: unknown symbol: loc_3279
          cpo  loc_3279
```

Linear-disasm desync — bytes around `0x3270` are data (a sprite
table), but the disassembler decoded them as instructions and
emitted a `cpo` to `0x3279` which doesn't fall on any instruction
boundary. **Fix in `disasm.py`**: only emit `loc_XXXX` for
addresses where the linear pass actually lands; mid-instruction
targets render as raw hex. (This is the version shipped in the
templates.)

After the fix, `just ci` showed two more diffs:

1. **End-of-file diff** — original tape has end_addr `35 00` and
   payload through `0x3502` (1283 bytes), reproduced has end_addr
   `35 02` (matching its actual payload). Fix: `--trailer-padding
   2` in `asm8080`, plus trim the asm to end at `0x3500`. Now the
   reproduced file matches the original 1291 bytes exactly.

2. **xxd diff** comparing `.bin` against `.gam`: nonsense —
   different formats. Fix: compare `.gam` against `.gam`.

After three iterations, `just ci` was clean. **Commit. Pass 0 done.**

## Pass 1 — Code/data split

Three obvious data regions:

### `quad_mask` at `0x3078` (4 bytes)

Spotted by: `lxi d, 3078h` followed by `add e ; mov e, a ; ldax d
; ana m`. The bytes `01 02 10 04` are exactly the RK86 character
codes for ▘▝▖▗ (the four quadrant glyphs). This is a 2x2-pixel
plotter's bitmask LUT.

### `row_addr` at `0x307C` (50 bytes)

Spotted by: `lxi h, 307Ch` followed by `add l ; mov l, a ; mov a,
m ; inx h ; mov h, m`. The bytes are 25 LE pointers, each 78
bytes apart, starting at `77C2h` — the top-left of the default text
window. Classic video-row LUT.

### Trailing zeros at `0x33A4..0x33FF` (92 bytes)

Spotted by: a long run of `nop` in the disasm. Replaced with
`ds 92`.

### Sprite blocks `0x3440..0x34A3`

Spotted by: 8 different `lxi h, 34xxh ; ... ; call plot_quad`
patterns. Each sprite has a `db width, height, <bitmap>` shape:

```asm
sprite_3450:                    ; offset 3450h - 16x7 sprite
        db   10h, 07h
        db   05h, 75h, 00h, 20h, 0C0h, 0F8h, 0E1h
        db   04h, 0FFh, 82h, 40h, 0FCh, 00h, 00h
```

### Title string at `0x340E` (18 bytes)

Spotted by: `lxi h, 340Eh ; call puts` from the entry point. The
bytes look like padded Latin gibberish: `20 20 20 20 70 20 77 20
6F 20 ...`. Decoded via the Cyrillic-as-Latin table in
[references/video.md](../references/video.md): `'p w o'` → "ПВО"
(Air Defence). Plus `' - 1987'` and `0Dh, 0`.

After all of these, `just ci` was still clean.

## Pass 2 — Labels and annotation

Replaced raw monitor-ROM addresses with the equates from
[references/monitor-rom.md](../references/monitor-rom.md).
Renamed seven routines:

| Was      | Became         | Why                                      |
|----------|----------------|------------------------------------------|
| loc_3000 | `plot_quad`    | uses row_addr LUT and quad_mask          |
| loc_31CF | `tone_short`   | EI/DI loop, period self-modified         |
| loc_31E4 | `rand`         | LFSR via 16-bit state                    |
| loc_3200 | `noise_burst`  | EI/DI driven by `rand` thresholds        |
| loc_3221 | `main`         | game-init entry from the title screen    |
| loc_3346 | `rand_mask`    | calls `rand` then shifts down            |
| loc_337B | `poll_key`     | short delay then `scan_kbd`              |
| 3400h    | `start`        | the `G 3400` entry point                 |

Each rename kept the original `loc_XXXX` in a trailing comment per
the playbook convention. All call/jump references updated via sed.

### Variables

Three variable slots inside the code regions:

- `var_31CB` (renamed `scan_cursor`) — the actor-walker cursor.
- `var_31CD` (renamed `scan_start`) — the actor-list head.
- `var_31FE` — 16-bit LFSR state for `rand`.

Plus one self-modifying immediate: the `mvi b, 1Ch` inside
`tone_short` at `0x31D0`. Labelled `tone_period` (on the opcode
byte) so callers do `sta tone_period + 1` to patch the period.

### The actor table

The biggest insight: what looked like a single 42-byte data block
at `0x3351` was actually **two 20-byte actor entries** plus an
`FFh` end-marker, walked by the engine at `loc_30AE` with
`lxi d, 0014h ; dad d` between iterations.

Per-entry layout extracted by tracing the engine:

| Offset | Meaning                                                |
|--------|--------------------------------------------------------|
| 0      | type — `00`=skip, `FF`=end, else active                |
| 1      | (unread by the type-dispatch path)                     |
| 2..3   | sprite ptr (LE) — used as HL for `plot_quad`           |
| 4      | mode — 0=direct sprite, else animated via frame table  |
| 5      | frame index (when mode≠0)                              |
| 6..7   | position: D=byte7 (x-pixel), E=byte6 (y-pixel)         |
| 8..    | motion / state used by subsequent passes               |

The two entries became:

- **`actor_helicopter`** at `0x3351` — type=01, sprite=`sprite_3450`
  (a 16x7 plane), pos D=1Bh E=10h. The moving target.
- **`actor_missile`** at `0x3365` — type=00 initially (skipped!),
  sprite=`sprite_3440` (a 4x4 projectile), pos D=60h E=2Ch. The
  player's missile, activated by writing `01h` to `missile_type`
  when the player fires.

Several fields had their own labels because they're accessed by
absolute address from main: `helicopter_pos`, `missile_pos`,
`missile_type`, etc.

### Final state

```text
$ wc -l PVO.asm
     655 PVO.asm
$ just ci
3000-3500  1281 bytes
diff tape/PVO.GAM.hex PVO.gam.hex
$
```

655 lines (down from 945 raw), all labelled, byte-exact round-trip.
Reading the source top-to-bottom now tells you what the game does —
helicopter moves on a script, player fires missile by some key
input, missile flies up, on collision both explode (the `noise_burst`
sequence runs through the six explosion sprites at `0x3460`–
`0x3498`).

## Lessons / caveats

- The off-by-2 `end_addr` quirk is real and required the
  `--trailer-padding` flag plus trimming the asm. Worth checking
  *every* tape against this.
- `disasm.py`'s default behaviour of emitting `loc_XXXX` references
  even when the target falls mid-instruction was a real footgun.
  The fixed version (in templates) is the right default.
- Skipping pass 1 (data identification) and going straight to
  labelling almost worked but left 30+ "garbage" instructions
  visible. Doing the data split first paid off.
- The "looks like a struct" trap — script_table looks struct-shaped
  because hand-written assembly **is** struct-shaped when the
  programmer is careful. No PL/M or C compiler involved here.
