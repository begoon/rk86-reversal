---
name: rk86-reversal
description: Reverse-engineer Intel 8080 / Radio-86RK programs from .rk / .rkr / .pki / .gam tape files into readable annotated assembly with byte-exact round-trip verification against the original tape. Trigger when the user asks to disassemble, reverse, analyze, or annotate an RK86 / Радио-86РК / Микроша game or program, or works with .rk / .gam / .pki / .rkr files.
---

# Radio-86RK reverse engineering

This skill turns a Radio-86RK (i8080) tape file into an annotated, idiomatic
`.asm` source that **assembles back to the exact original bytes**.

The byte-exact round-trip is the load-bearing invariant. Every edit you
make to the `.asm` is followed by a build + diff against the original
tape; if the diff is non-empty, you've broken something and must fix it
before continuing. This is what keeps a long manual reversing session
from drifting into nonsense.

## When to use

- User has a `.rk`, `.rkr`, `.pki`, or `.gam` file and wants the
  source.
- User wants to understand, modify, or port an RK86 game (`ПВО`,
  `lestnica`, `klad`, `xonix-86`, …) or system program.
- User asks about `i8080` / `8080` assembly **in the context of**
  Radio-86RK, Микроша, Партнёр, Апогей-БК-01, or compatibles.

This skill is not for generic 8080 work (CP/M, Altair). The Radio-86RK
hardware contract — monitor ROM, video timing, tape format — is
specific; raw 8080 reversing is similar but not identical.

## Workflow at a glance

Three passes. Don't reorder them.

1. **Bootstrap** — extract the payload, run a linear disassembler,
   confirm round-trip succeeds before changing anything. See
   [playbook/reversing-workflow.md](playbook/reversing-workflow.md).
2. **Split code from data** — find the regions where the linear
   disassembler decoded data as instructions. Convert to `db` / `dw`
   / `ds`. Round-trip after each block.
3. **Annotate** — semantic labels (preserving original `loc_XXXX`
   addresses in trailing comments), monitor-ROM equates, char
   comments on byte literals, video-memory decodes.

The full procedure (with tape-file quirks, the linear-disasm desync
failure mode, and the order of operations) is in
[playbook/reversing-workflow.md](playbook/reversing-workflow.md).
The patterns you'll see again and again — quadrant graphics tables,
video-row LUTs, EI/DI sound, LFSR RNG, actor-table walkers — are in
[playbook/idioms.md](playbook/idioms.md).

## First steps for a new reversal

When the user starts a new reversing task, do these in order
**before** opening the disassembly. These steps establish the
byte-exact pipeline; without it, you have no ground truth.

### 1. Identify the tape file

Ask the user (or check `ls`) for the path to the original tape
file. It will be named `<NAME>.<EXT>` where `<EXT>` is one of
`rk`, `rkr`, `pki`, `gam` (case may vary). Note the load address —
either the user knows it, or `tobin.py` will print it.

### 2. Scaffold the project directory

If the tape file is not already in a clean disassembly project,
create one and copy the templates from this skill:

```bash
mkdir -p <project>/tape
cp <tape-file> <project>/tape/
cp <SKILL_DIR>/templates/disasm.py        <project>/
cp <SKILL_DIR>/templates/tobin.py         <project>/
cp <SKILL_DIR>/templates/extract.py       <project>/   # optional
cp <SKILL_DIR>/templates/Justfile         <project>/
cp <SKILL_DIR>/templates/asm-skeleton.asm <project>/
cp <SKILL_DIR>/templates/project-README.md <project>/README.md
cd <project>
git init && git add -A && git commit -m "scaffold"
```

Then edit `<project>/Justfile` and `<project>/README.md` to set
`NAME`, `EXT`, and `ORG` to match the tape file.

### 3. Bootstrap

```bash
just initial      # tape/<NAME>.<EXT> → <NAME>.bin (prints ORG)
just disasm       # <NAME>.bin       → <NAME>.asm (linear)
just ci           # build + byte-diff vs tape/<NAME>.<EXT>
```

If `just ci` shows a diff, the tape has a quirk — most often the
off-by-2 `end_addr` issue. See
[playbook/common-pitfalls.md](playbook/common-pitfalls.md).
Resolve before proceeding. Commit when `just ci` is clean.

### 4. Begin reversing

Now follow the three-pass workflow in
[playbook/reversing-workflow.md](playbook/reversing-workflow.md).
`just ci` after every edit. Empty diff = green.

## Project layout

After scaffolding, the project looks like:

```text
<project>/
  tape/<NAME>.<EXT>      ← original tape file (do not modify)
  disasm.py              ← from templates/
  tobin.py               ← from templates/
  extract.py             ← from templates/, optional asset extractor
  Justfile               ← from templates/, edit NAME / EXT / ORG / PAD
  asm-skeleton.asm       ← reference for the equates pre-amble
  README.md              ← from templates/, status checklist
  <NAME>.bin             ← created by `just initial`
  <NAME>.asm             ← created by `just disasm`, edited by hand
  extracted/             ← optional, populated by `python3 extract.py`
```

## Reference material (read on demand)

- [references/memory-map.md](references/memory-map.md) — address
  space, monitor variables (7600h–765Fh), peripherals.
- [references/monitor-rom.md](references/monitor-rom.md) — F800h
  jump table (`getc`, `putc`, `puts`, `inpblock`, …), calling
  conventions, monitor commands.
- [references/video.md](references/video.md) — video RAM layout,
  character set, control codes, ESC-Y cursor positioning,
  Cyrillic-as-Latin string encoding.
- [references/keyboard.md](references/keyboard.md) — matrix scan,
  key codes returned by `getc` / `kbhit` / `scan_kbd`.
- [references/tape.md](references/tape.md) — `.rk` / `.rkr` / `.pki`
  / `.gam` formats, checksum algorithm, common encoder quirks
  (off-by-2 `end_addr` requiring `--trailer-padding`).
- [references/opcodes.md](references/opcodes.md) — i8080 opcode
  field layout, undocumented aliases, the `ANA`-half-carry quirk,
  cheat sheet of frequently-seen byte sequences.

## Playbook (read while working)

- [playbook/reversing-workflow.md](playbook/reversing-workflow.md)
  — the full three-pass procedure with each step's success
  criterion.
- [playbook/idioms.md](playbook/idioms.md) — recurring patterns:
  video-row LUT, 2x2 quadrant bitmask, self-modifying immediate,
  EI/DI sound, LFSR RNG, actor-table walker.
- [playbook/common-pitfalls.md](playbook/common-pitfalls.md) — the
  failure modes you'll hit (linear-disasm desync, missing labels,
  `end_addr` off-by-2, address-vs-file-offset confusion).

## Templates

- [templates/disasm.py](templates/disasm.py) — linear i8080
  disassembler. Emits `asm8080`-compatible syntax. Only emits
  `loc_XXXX` references for addresses that fall on instruction
  boundaries (mid-instruction targets render as raw hex), so the
  output always assembles even when the linear pass desyncs on a
  data block.
- [templates/tobin.py](templates/tobin.py) — strips the tape
  envelope (`E6` sync + 4-byte address header + 3-byte trailer)
  from a `.rk` / `.rkr` / `.pki` / `.gam` to produce a raw `.bin`.
- [templates/Justfile](templates/Justfile) — the build/test
  pipeline (`just ci` runs assemble + xxd-diff). Customise the
  `NAME` and `EXT` variables for your tape.
- [templates/extract.py](templates/extract.py) — companion asset
  extractor for after the disassembly round-trips. Provides
  `decode_rk86`, `extract_zstring`, `render_screen` (replays a
  string with ESC-Y positioning into a 25×64 grid), and a
  record-stream level dumper. Edit the addresses near the bottom
  for your project.

## Required tools

- `bunx asm8080` — the assembler that round-trips with the
  templates. Browser/CLI builds at
  https://github.com/begoon/asm8 (also available as `asm8080` on
  npm).
- `python3` — for `disasm.py` and `tobin.py`.
- `just` — the task runner (any equivalent is fine if you prefer
  `make`).
- `xxd` and `diff` — for the round-trip check.

## Examples

- [examples/pvo-walkthrough.md](examples/pvo-walkthrough.md) — a
  worked example: how `tape/PVO.GAM` (the 1987 air-defence game)
  was taken from raw bytes to a fully labelled source.
- [examples/klad-walkthrough.md](examples/klad-walkthrough.md) — a
  companion example focused on Pass 2–3: identifying procedure
  entry points, naming variables in-place, and decoding a
  type-LUT-driven level format. Skim if you're past the
  round-trip and need to sharpen the labelling pass.
- [examples/hello.gam](examples/hello.gam) — a 13-byte "hi" program
  in canonical `.gam` envelope (load address `3000h`). Useful as a
  smoke-test target for the pipeline:
  `python3 templates/tobin.py examples/hello.gam` should print
  `org 3000h` and emit `hello.bin`.

## Tests

- [tests/test_templates.py](tests/test_templates.py) — regression
  test for `tobin.py` (all four formats + off-by-2 quirk + bad
  input) and `disasm.py` (instruction-boundary label invariant).
  Run `python3 tests/test_templates.py`; "ok" = green.
