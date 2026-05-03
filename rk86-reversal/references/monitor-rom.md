# Monitor ROM (F800h–FFFFh)

The monitor ROM is the stable ABI of the RK86. Programs call into
its 2-byte-aligned jump table at F800h; the actual implementations
can be relocated between ROM revisions but the table addresses are
fixed. Always call the slot, never the internal entry point.

Sources:
- ROM listing: <https://github.com/begoon/rk86-monitor>
- Interactive viewer: <https://rk86.ru/monitor>

## Jump table

| Addr  | Name     | In                                  | Out                                 | Notes                                 |
|-------|----------|-------------------------------------|-------------------------------------|---------------------------------------|
| F800h | start_rom| —                                   | — (no return)                       | Cold start, reinitialise everything   |
| F803h | getc     | —                                   | A = key code                        | Blocks until a key is pressed         |
| F806h | inpb     | A = FFh for sync byte               | A = byte, CY on error               | Read one byte from tape               |
| F809h | putc     | C = character                       | —                                   | Print char; control codes handled     |
| F80Ch | outb     | C = byte                            | —                                   | Write one byte to tape                |
| F80Fh | —        | C = character                       | —                                   | Alias of `putc` (reserved slot)       |
| F812h | kbhit    | —                                   | A = key code or 0                   | Non-blocking keyboard check           |
| F815h | hexb     | A = byte                            | —                                   | Print A as two hex digits             |
| F818h | puts     | HL = string ptr                     | —                                   | Print zero-terminated string          |
| F81Bh | scan_kbd | —                                   | A = FFh / FEh / code                | FFh=none, FEh=РУС/ЛАТ, else code      |
| F81Eh | getxy    | —                                   | HL = `(y<<8)\|x`                    | Current cursor position               |
| F821h | curc     | —                                   | A = char under cursor               | Read character at cursor              |
| F824h | inpblock | HL = offset                         | HL = start, DE = end, BC = checksum | Read block from tape                  |
| F827h | outblock | HL = start, DE = end                | BC = checksum                       | Write block to tape                   |
| F82Ah | chksum   | HL = start, DE = end                | BC = checksum                       | Block checksum                        |
| F82Dh | video    | —                                   | —                                   | Reinitialise video controller         |
| F830h | getlim   | —                                   | HL = memory limit                   | Monitor's upper memory limit          |
| F833h | setlim   | HL = memory limit                   | —                                   | Change upper memory limit             |

## Common non-table entry points

| Addr  | Name         | Notes                                             |
|-------|--------------|---------------------------------------------------|
| F836h | entry_start  | Cold start (banner + prompt) — not via table      |
| F86Ch | prompt_loop  | `JMP F86Ch` = "exit back to monitor prompt"       |

`F86Ch` is the canonical "warm exit" target — it returns to the `>`
prompt without reinitialising the screen. Programs use it instead
of returning, since they were typically launched with `G` and the
return address on the monitor's stack is not always reliable.

## Recommended equates for new disassemblies

Add at the top of `<NAME>.asm`:

```asm
; Monitor ROM jump-table entries.
start_rom       equ  0F800h
getc            equ  0F803h
inpb            equ  0F806h
putc            equ  0F809h
outb            equ  0F80Ch
kbhit           equ  0F812h
hexb            equ  0F815h
puts            equ  0F818h
scan_kbd        equ  0F81Bh
getxy           equ  0F81Eh
curc            equ  0F821h
inpblock        equ  0F824h
outblock        equ  0F827h
chksum          equ  0F82Ah
video           equ  0F82Dh
getlim          equ  0F830h
setlim          equ  0F833h
prompt_loop     equ  0F86Ch
```

Then replace `call 0F809h` with `call putc` etc. via sed:

```bash
sed -i '' \
  -e 's/call 0F803h$/call getc/' \
  -e 's/call 0F809h$/call putc/' \
  -e 's/call 0F818h$/call puts/' \
  -e 's/call 0F81Bh$/call scan_kbd/' \
  ...
  <NAME>.asm
```

You can prune the equates list to only those actually referenced —
unused `equ`s don't cost any bytes but add noise.

## Calling convention

Monitor routines are **not** register-preserving. The minimum
guarantee is that the routine's documented output registers are
correct on return; everything else may be clobbered, including
flags. Always save everything you need:

```asm
        push h
        push d
        push b
        push psw
        call putc
        pop  psw
        pop  b
        pop  d
        pop  h
```

In practice:
- `putc` (F809h) clobbers PSW, B, D, H.
- `getc` (F803h) returns key in A; clobbers PSW.
- `puts` (F818h) walks HL to terminator; clobbers everything.
- `hexb` (F815h) prints A; clobbers PSW, B, C.
- `inpblock` / `outblock` clobber everything; results in HL, DE, BC.

## Monitor commands

The prompt accepts a single letter followed by up to three hex
arguments separated by spaces or commas, terminated by Enter (or `.`
to abort back to the prompt). `?` is echoed on a parse error.

| Cmd | Args                   | Action                                                         |
|-----|------------------------|----------------------------------------------------------------|
| `D` | `start,end`            | Dump memory as hex, 16 bytes per line                          |
| `L` | `start,end`            | List memory as text (printable chars; others as `.`)           |
| `F` | `start,end,byte`       | Fill `start..end` inclusive with `byte`                        |
| `S` | `start,end,byte`       | Search `start..end` for `byte`, report addresses               |
| `T` | `src_start,src_end,dst`| Transfer (copy) `src_start..src_end` to `dst`                  |
| `C` | `a_start,a_end,b_start`| Compare two blocks, report differences                         |
| `M` | `addr`                 | Modify memory — shows current byte, type new one or Enter/`.`  |
| `G` | `addr[,breakpoint]`    | Go — jump to `addr`, optionally set a breakpoint first         |
| `I` | `[offset]`             | Input block from tape; optional tape-constant `offset`         |
| `O` | `start,end[,const]`    | Output block `start..end` to tape; optional write-timing const |
| `R` | `start,end`            | Read block from ROM-disk (PPI D14 at A000h)                    |
| `X` | —                      | Print saved registers (after G or a breakpoint)                |
| `U` | —                      | Jump to F000h (ROM-extension slot)                             |

`G`'s breakpoint is implemented by patching `RST 6` (`F7h`) at the
target address; the original byte is saved in `stop_addr_value`
(7625h). When the breakpoint fires, the monitor saves all registers
into the 7614h–761Eh storage, restores the byte, and returns to the
prompt. `X` prints that saved state.

## Skeleton program

```asm
        org  3000h              ; any address in 0000h..75FFh
        lxi  sp, 75FFh

        lxi  h, hello
        call 0F818h             ; puts
        jmp  0F86Ch             ; back to monitor prompt

hello:  db   'hi, world', 0Dh, 0Ah, 0
```

Load with `I` (or `I 00 3000` to copy a 0x3000-loading file to
0x3000), then run with `G 3000`.
