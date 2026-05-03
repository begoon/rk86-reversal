# RK86 skills

*[По-русски](README.ru.md)*

Claude skills for reverse-engineering Soviet-era Intel 8080 programs
written for the Radio-86RK and compatible machines (Микроша,
Партнёр-01.01, Апогей-БК-01, Криста, …).

## What's here

- **[`rk86-reversal/`](rk86-reversal/)** — the main skill: take a
  `.rk` / `.gam` / `.pki` / `.rkr` tape file and produce an
  annotated `.asm` source that re-assembles to the byte-exact
  original.

## Using it

The skill is a directory tree, not a single file. Point your Claude
client at it (or symlink/copy `rk86-reversal/` into your skills
directory). The skill auto-triggers when a user asks about
disassembling, reversing, or analysing an RK86 program; otherwise
it stays out of the way.

When the skill is active, Claude will:

1. Set up a project layout in the user's working directory using
   the templates (`disasm.py`, `tobin.py`, `Justfile`).
2. Walk the three reversing passes (bootstrap → code/data split →
   semantic labelling) defined in
   [`rk86-reversal/playbook/reversing-workflow.md`](rk86-reversal/playbook/reversing-workflow.md).
3. Verify byte-exact round-trip after every edit via `just ci`.

Reference material (memory map, monitor ROM, video, keyboard, tape
format, opcodes) is split into separate files under
[`rk86-reversal/references/`](rk86-reversal/references/) and read
on demand.

## Source material

Most of the hardware reference content originated in the
[`pvo` proving-ground repo](https://github.com/begoon/pvo),
where the `ПВО` 1987 game was the first end-to-end test of the
workflow. The `examples/pvo-walkthrough.md` retraces that session.

## License

MIT — see [LICENSE](LICENSE).

[`begoon/asm8`](https://github.com/begoon/asm8) is the assembler
this skill targets; separate project, separate license.
