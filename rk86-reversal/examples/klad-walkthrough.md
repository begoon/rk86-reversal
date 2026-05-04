# KLAD walkthrough — Passes 2–3

`pvo-walkthrough.md` covers the round-trip + code/data split. This
companion log focuses on the *later* passes: what to do once `just
ci` is green and the disasm has no garbled instruction sequences,
but it's still 7000 lines of `loc_XXXX:` and bare hex addresses.

The subject is `KLAD.RK` (1987, Riga, by E. Puysis-Puyshe) — a
mostly contiguous binary at `org 0000h` with one giant level-data
block, four monsters, one player, and 19 levels.

The full reversed source lives at <https://github.com/begoon/klad>.
This document captures the techniques that worked, not the
play-by-play.

## Starting state

End of Pass 1:

- 1645-byte BSS / level-table block at `0x01F6..0x0882` separated
  out as `db`.
- 19 levels at known addresses (level 0 at `0x18B0`, level 1 at
  `0x0B35` parked in an early gap, levels 2–18 contiguous in
  `0x18B0..0x334F`).
- Welcome string at `0x1612` extracted as `db`.
- Round-trip green with `--trailer-padding 1` (this tape has the
  off-by-1 quirk variant).
- All entry points still named `loc_XXXX:`.

The asm has roughly 130 labels at this point. About 20 are
procedure entries; the rest are jump-targets inside those
procedures.

## Pass 2a: identify procedure entry points

The single most useful command in Pass 2:

```bash
grep -oE 'call (loc_[0-9A-F]{4})' KLAD.asm |
    awk '{print $2}' |
    sort | uniq -c | sort -rn
```

This rank-orders labels by how often they're `call`-ed. The
output for KLAD:

```text
   4 loc_11F3
   4 loc_1021
   4 loc_1004
   4 loc_0FC0
   4 loc_0E4A
   2 loc_1546
   1 loc_15C7
   1 loc_15A1
   1 loc_1586
   1 loc_14B1
   1 loc_1460
   1 loc_13A4
   1 loc_1181
   1 loc_1168
   1 loc_1039
   1 loc_08EB
   1 loc_0100
```

That's 17 entry points. Combine with the previously-named ones
(`game_init`, `game_restart`, `main_loop`, `clear_state`,
`coord_to_screen`, `xlat_glyph`, `pickup_item`, `plot_char`,
`load_level_state`) and you have the full set: ~25 procedures
total. Everything else is internal.

**Rename only those.** The remaining ~100 `loc_XXXX:` labels are
basic-block targets like "the bottom of the for-loop in
`process_player`". Renaming them adds noise without adding
information.

## Pass 2b: name procedures by their call sites

Read each entry point's first 5–10 instructions and its caller
context. Most names fall out:

- `loc_0100`: called once from `game_restart`, between
  `clear_state` and `load_level_state`. Walks records into the
  maze map. → `render_level`.
- `loc_08EB`: called from `main_loop` right after `scan_kbd`,
  reads `player_x`/`player_y`, checks the cell below, dispatches
  on `last_key`. → `process_player`.
- `loc_0E4A`: called inside `update_actors` for each actor.
  Reads `saved_xy_a` (which the caller set to the actor's
  current xy), examines neighbouring cells, writes `player_pos`
  with the chosen new cell. → `actor_step_ai`.
- `loc_0FC0`: scans 4 actors looking for one whose xy matches
  the current target. → `actor_player_collision`.
- ... and so on for the rest.

After all 18 renames, `main_loop` reads as pseudocode:

```asm
main_loop:
        call scan_kbd
        sta  last_key
        call process_player
        call update_actors
        call check_player_caught
        call handle_speed_keys
        call handle_wall_break_keys
        call handle_wall_break_keys     ; called twice — runs the break
                                        ; animation 2 cells per frame
        call check_end_level
        ...
```

That's the win. The remaining `loc_XXXX:` labels inside
`process_player` are just `if/else` branches; they don't need
names.

## Pass 2c: in-place variable labels

Once the procedures are named, naming the working variables is
the next leverage. KLAD has 35-ish variables across `0x0240`,
`0x0883..0x088D`, `0x08B1..0x08BD`, `0x0AD4..0x0AD9`, and
`0x0FAA..0x0FBF`.

I started with `equ` at the top of the file (one block, easy to
see all vars) and switched to **in-place labels** in the data
blocks before finalising. The latter is stricter but reads
better — variables show up where they live, alongside their
initial tape values.

Surgery is the same in both cases: cross-reference the addresses
that bare-address instructions read/write, decide on names, then
either add equates or split data blocks and add labels. **Don't
rename until you know what each address means** — guessing wrong
and renaming everything to `var_XXXX` produces noise as
durable-looking as `loc_XXXX`.

The ground rules for variable naming I ended up with:

- A run of `lhld X / shld X` only (never `lda`/`sta`) → 16-bit
  pointer or word var. Name it as a word.
- A run of `lda X / sta X` only → byte var.
- `lda X / inr a / sta X` → counter. Look for the `cpi N` that
  decides what to do when it reaches a threshold; that gives
  the units (frames? hits? lives?).
- `lxi h, X / mov a, m / cpi N` after a level-load routine → X
  is an init variable (read once); the matching live variable
  is the destination of the next `sta` / `shld`.

After splitting all the data blocks and renaming the operand
references, the diff against the binary is unchanged but the
asm has moved from "operates on bytes 0x0240, 0x0241, 0x0883,
..." to "operates on `level_num`, `level_ptr`, `maze_map_base`,
...".

## Pass 3: stop here

A reasonable Pass 3 endpoint is:

- All procedure entries named.
- All variables named with in-place labels.
- All bare addresses inside instruction operands replaced (with
  a label name or a `name+offset` expression for second-byte
  references).
- A few key annotations on non-obvious code (the wall-break
  state machine, the actor cooldown counter, the
  init-vs-live convention for player/actor state).
- README documenting the level format (record stream, type LUT,
  metadata trailer).

Trying to comment every line is busywork. The disasm + names
already tell the *what*; comments only need to fill in the
*why*: hidden constraints, weird hardware quirks, magic numbers.

## Asset extraction

The companion to the disassembly is an `extract.py` that turns
the binary into readable text dumps:

- `extracted/intro.screen.txt` — the welcome/instructions
  message rendered as a 25×64 grid (Cyrillic decoded).
- `extracted/intro.raw.txt` — same but with `[CLS]` and
  `[CURSOR row=N col=M]` annotations for the control codes.
- `extracted/glyph_lut.txt` — the type-code → glyph table.
- `extracted/levels/level_NN.txt` — for each of the 19 levels,
  the parsed record list plus an ASCII rendering.

`templates/extract.py` is the starting skeleton. Edit it to
point at your binary's known string addresses, level pointer
table base, and record format. For KLAD it took ~80 lines of
mostly addresses + a 2D-grid renderer for the level data.

Once it works, the result is a *human-reviewable* dump of every
asset in the binary — invaluable for catching disasm mistakes
(if a level renders garbage, your record-format spec is off; if
the welcome string has stray bytes, your zero-terminator search
went past it).

## What the gameplay tells you

A surprising amount of structural information lives in the
welcome screen. KLAD's says:

> "ВЫ ИЗОБРАЖАЕТЕСЬ ✿, БЕТОННЫЕ СТЕНЫ X, ДВЕРИ ] И [, МОСТИКИ ─,
> ЛЕСТНИЦЫ #."

That's seven type-LUT entries identified before you've read a
single record. Always decode the welcome string *first*; it's
authored documentation of the game's data model.
