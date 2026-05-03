# Intel 8080 opcode reference

A quick reference for the parts of the 8080 ISA that come up while
reversing — and the quirks that distinguish hand-written assembly
from random bytes.

## Opcode field layout

### Register index in `mov`, `mvi`, arithmetic-with-r

| r | 0 | 1 | 2 | 3 | 4 | 5 | 6     | 7 |
|---|---|---|---|---|---|---|-------|---|
|   | B | C | D | E | H | L | M=(HL)| A |

So `mov a, m` is `01 111 110` = `7E`. `mvi b, n` is `00 000 110 nn`
= `06 nn`.

### Register pair in `lxi`, `push` / `pop`, `dad`, `inx` / `dcx`, `ldax` / `stax`

| rp | 00 | 01 | 10 | 11 |
|----|----|----|----|----|
|    | BC | DE | HL | SP |

`push` / `pop` substitute `PSW` for the `11` slot (so `11` = SP for
`LXI` / `DAD` / `INX` / `DCX` but PSW for `PUSH` / `POP`).

So `lxi h, n16` is `21 nl nh` (`00 100 001`). `push psw` is `F5`
(`11 110 101`).

### Condition codes (in `j<cc>`, `c<cc>`, `r<cc>`)

| cc | 000 | 001 | 010 | 011 | 100 | 101 | 110 | 111 |
|----|-----|-----|-----|-----|-----|-----|-----|-----|
|    | NZ  | Z   | NC  | C   | PO  | PE  | P   | M   |

So `jnz a16` is `C2 al ah`. `cz a16` is `CC al ah`. `rm` is `F8`.

## Undocumented / alias opcodes

The i8080 leaves several unused opcodes which behave as NOP but are
distinct in a disassembler's eyes — spotting them often means
"this byte is actually data, not code":

| Bytes                                          | Nominal behavior     |
|------------------------------------------------|----------------------|
| `08h`, `10h`, `18h`, `20h`, `28h`, `30h`, `38h`| NOP (alias)          |
| `CBh`                                          | JMP (alias of `C3h`) |
| `D9h`                                          | RET (alias of `C9h`) |
| `DDh`, `EDh`, `FDh`                            | CALL (alias of `CDh`)|

Real RK86 code almost never uses these aliases — they exist for
completeness. If a linear disassembler reports `db 18h` or treats
`CBh` as JMP, you're probably looking at data.

## The ANA half-carry quirk

Unlike `ADD` / `SUB` where half-carry is computed from bit 3 of
`(A + op)`, `ANA r` / `ANI n` sets HF from bit 3 of **`A | r`**
(logical OR of the operand and the accumulator). This is a real
i8080 quirk documented in the Intel 8080 Programmer's Manual.

Code that branches on HF after an AND is relying on that formula,
not on the result.

In practice: very few RK86 programs use this. If you see a `JM` /
`JP` / `JPE` / `JPO` after `ANA` / `ANI`, expect this behaviour.
HF on AND is not the same as on ADD.

## Opcode density notes

- `00`–`3F`: load/store/inc/dec, the "register-rich" half. Lots of
  variation; data full of these probably isn't code.
- `40`–`7F`: `mov` instructions (one register to another, no
  immediate). Code densely packed with `mov`s is real code; data
  full of bytes in this range looks like character data (ASCII or
  KOI-7 N2).
- `76`: `HLT`. Almost never used in user programs. Seeing `HLT` in
  the disasm usually means data interpreted as code.
- `80`–`BF`: ALU operations between registers. `ADD A, r`, `SUB A,
  r`, etc. Less dense in real code than `mov`.
- `C0`–`FF`: control flow + immediate ALU. Lots of jumps, calls,
  `cpi`. Real code has many of these.

## Frequently-seen byte sequences (cheat sheet)

| Sequence                          | Meaning                         |
|-----------------------------------|---------------------------------|
| `31 FF 75`                        | `lxi sp, 75FFh` — stack init    |
| `CD 18 F8`                        | `call puts`                     |
| `CD 09 F8`                        | `call putc`                     |
| `CD 03 F8`                        | `call getc`                     |
| `CD 15 F8`                        | `call hexb` — print A as 2 hex  |
| `CD 24 F8`                        | `call inpblock`                 |
| `CD 27 F8`                        | `call outblock`                 |
| `C3 6C F8`                        | `jmp F86Ch` — to monitor prompt |
| `C3 00 F8`                        | `jmp F800h` — cold reset        |
| `0E 1F CD 09 F8`                  | clear screen                    |
| `0E 1B CD 09 F8 0E 59 CD 09 F8 …` | ESC-Y cursor positioning        |
| `2A 00 76`                        | `lhld 7600h` — cursor address   |
| `3A 06 76`                        | `lda 7606h` — РУС/ЛАТ flag      |
| `FE 03 CA 00 F8`                  | `cpi 03h ; jz F800h` — Ctrl-C   |
| `01 02 10 04`                     | quadrant bitmask (▘▝▖▗)         |
| `00 4D 1D 99 93 … 27`             | manual VG75 video reinit        |

Control-code checks on `getc` results (`CPI 08h / 18h / 19h / 1Ah`)
almost always indicate cursor-key handling.

Self-modifying `MVI A, nn` followed by a `STA <addr>` elsewhere is
a common idiom for storing inline state without spending a RAM
byte. Look for `<addr>` matching the address of a nearby `mvi` /
`lxi` immediate.

## Hand-disassembly minimum

If a disassembler is not available, you can decode the most common
instructions by hand:

```text
01 nl nh        lxi b, n
06 nn           mvi b, nn
0E nn           mvi c, nn
11 nl nh        lxi d, n
16 nn           mvi d, nn
1E nn           mvi e, nn
21 nl nh        lxi h, n
26 nn           mvi h, nn
2E nn           mvi l, nn
3E nn           mvi a, nn
22 al ah        shld <a>
2A al ah        lhld <a>
32 al ah        sta <a>
3A al ah        lda <a>
C3 al ah        jmp <a>
CD al ah        call <a>
C9              ret
FE nn           cpi nn
```

That covers ~80% of typical code-density.
