# Memory map

The Radio-86RK monitor ROM defines the hardware contract; the layout
below is fixed across all RK86-compatible machines (Радио-86РК,
Микроша, Партнёр, Апогей-БК-01, Криста, …).

## Address space

| Range       | Contents                                                       |
|-------------|----------------------------------------------------------------|
| 0000h–75FFh | Free user RAM (30 KB on a 32 KB machine)                       |
| 7600h–765Fh | Monitor variables (see below)                                  |
| 7660h–76CFh | Monitor stack (grows down from 76CFh)                          |
| 76D0h–7FF3h | Video memory — 30 rows × 78 cols = 2340 B                      |
| 8000h–8003h | PPI D20 (keyboard) — К580ВВ55                                  |
| A000h–A003h | PPI D14 (tape / ROM-disk) — К580ВВ55                           |
| C000h–C001h | CRT controller — К580ВГ75                                      |
| E004h–E008h | DMA — К580ВТ57                                                 |
| F000h       | ROM extension slot (`U` command jumps here)                    |
| F800h–FFFFh | Monitor ROM (2 KB)                                             |

`memory_top = 75FFh` is the documented upper bound of free user
memory; programs typically start with `lxi sp, 75FFh` (or any lower
address). The monitor itself runs with `SP = 76CFh`.

## Monitor variables (7600h–765Fh)

| Addr  | Name              | Size | Meaning                                    |
|-------|-------------------|------|--------------------------------------------|
| 7600h | `cursor_addr`     | 2    | Video-RAM address of the cursor cell       |
| 7602h | `cursor_xy`       | 2    | `(Y,X)` — H=row, L=col                     |
| 7604h | `ap2_seq`         | 1    | Byte index in an АР2 escape sequence       |
| 7605h | `pressed_key`     | 1    | FFh = key held, 00h = released             |
| 7606h | `ruslat_flag`     | 1    | 00h = LAT, FFh = RUS                       |
| 7609h | `keyboard_repeat` | 2    | L = key code, H = autorepeat counter       |
| 760Dh | `temp_sp`         | 2    | Temp SP slot used by monitor commands      |
| 7614h | `pc_storage`      | 2    | Saved PC (G-command / breakpoint)          |
| 7616h | `hl_storage`      | 2    | Saved HL                                   |
| 7618h | `bc_storage`      | 2    | Saved BC                                   |
| 761Ah | `de_storage`      | 2    | Saved DE                                   |
| 761Ch | `sp_storage`      | 2    | Saved SP                                   |
| 761Eh | `af_storage`      | 2    | Saved A+PSW                                |
| 7623h | `stop_addr`       | 2    | Breakpoint address                         |
| 7625h | `stop_addr_value` | 1    | Original byte replaced by the breakpoint   |
| 7626h | `jump_to_go`      | 3    | `C3 xx xx` trampoline rewritten by `G`     |
| 7627h | `cmd_param_1`     | 2    | 1st parameter of the active command        |
| 7629h | `cmd_param_2`     | 2    | 2nd parameter                              |
| 762Bh | `cmd_param_3`     | 2    | 3rd parameter                              |
| 762Dh | `param_2_present` | 1    | FFh if the 2nd parameter was supplied      |
| 762Eh | `tape_polarity`   | 1    | Detected polarity of the tape input        |
| 762Fh | `tape_read_const` | 1    | Default `2Ah` (≈591 µs / bit)              |
| 7630h | `tape_write_const`| 1    | Default `1Dh` (≈406 µs / bit)              |
| 7631h | `memory_limit`    | 2    | Top-of-RAM reported by `getlim`            |
| 7633h | `kbd_buf`         | 32   | Keyboard ring buffer                       |
| 76CFh | `stack_bottom`    | —    | Monitor SP                                 |

`cursor_addr` at 7600h is handy for direct-to-video tricks: `lhld
7600h`, then write bytes through `(HL)`. `putc` updates it for you.

`jump_to_go` at 7626h is how user code is launched. The `G` command
writes the target into 7627h/7628h and does a plain `JMP 7626h`.
The slot doubles as the return-to-breakpoint vector: the `RST 6`
handler pushes flags/PC then returns through this trampoline so you
can resume with another `G`.

`ap2_seq` at 7604h tracks monitor escape-sequence state. Only
`ESC Y y x` is implemented: `1Bh` arms the sequence, the next byte
must be `Y`, and the two bytes after that set `row+20h`, `col+20h`.
Any other second byte aborts the sequence and is printed literally.

## Why programs use `lxi sp, 75FFh`

The user-RAM ceiling is 75FFh. Stack grows downward, so initialising
SP to 75FFh means the first `push` writes to 75FEh / 75FFh — the
top two bytes of free RAM. As long as the program's data and stack
don't collide, that's the canonical safe initialisation.

A small minority of programs use a lower SP (e.g. 7000h) because
they need RAM above the stack for sprite buffers or load-time
relocation; those are rare.

## Stack discipline across monitor calls

Monitor ROM routines are *not* register-preserving. They save what
they need internally but you must save anything you care about:

- `putc` (F809h) clobbers PSW, B, D, H.
- `getc` (F803h) clobbers PSW, returns key code in A.
- `puts` (F818h) walks via HL until it sees `00`, clobbers all of
  PSW, BC, DE, HL.
- `inpblock` / `outblock` clobber everything; results returned in
  HL/DE/BC.

Always wrap calls with `push` / `pop` of registers you need to keep.
