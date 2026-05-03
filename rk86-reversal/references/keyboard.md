# Keyboard

## Hardware (К580ВВ55 "D20" at 8000h)

| Addr  | Role                                                  |
|-------|-------------------------------------------------------|
| 8000h | Port A — row scan mask (output, active low)           |
| 8001h | Port B — column data (input, active low)              |
| 8002h | Port C — modifier keys + tape I/O                     |
| 8003h | Control word (monitor programs `8Bh` at cold start)   |

Port C bits (8002h, active low):

- bit 5 — SHIFT (СС)
- bit 6 — CTRL (УС)
- bit 7 — РУС/ЛАТ
- bits 0–3 — tape in/out and speaker

### Raw matrix scan idiom

```asm
        mvi  a, 0FDh            ; select row 1 (0 = active)
        sta  8000h
        lda  8001h              ; read columns
        cma                     ; 1 = pressed
```

Prefer the monitor's `getc` / `kbhit` / `scan_kbd` over raw matrix
reads — they handle autorepeat, РУС/ЛАТ toggling, and debouncing.
You see raw scan only in:
- Programs that need very fast response and skip the buffer.
- Games that read multiple keys simultaneously (driving + firing).
- Custom keyboard layouts.

## Key matrix

Full 8×8 matrix (write `~(1<<row)` to 8000h, read 8001h, invert).
Cells name the **RK86 keycap**, not a PC key:

| Row | Bit 0     | Bit 1   | Bit 2   | Bit 3 | Bit 4 | Bit 5 | Bit 6 | Bit 7 |
|-----|-----------|---------|---------|-------|-------|-------|-------|-------|
| 0   | ↖ (home)  | СТР     | АР2     | Ф1    | Ф2    | Ф3    | Ф4    | —     |
| 1   | TAB       | `` ` `` | ПС/CR   | ЗБ/BS | ←     | ↑     | →     | ↓     |
| 2   | 0         | 1       | 2       | 3     | 4     | 5     | 6     | 7     |
| 3   | 8         | 9       | `*`/`:` | `;`   | `,`   | `-`   | `.`   | `/`   |
| 4   | `Ю`/`@`   | A/А     | B/Б     | C/Ц   | D/Д   | E/Е   | F/Ф   | G/Г   |
| 5   | H/Х       | I/И     | J/Й     | K/К   | L/Л   | M/М   | N/Н   | O/О   |
| 6   | P/П       | Q/Я     | R/Р     | S/С   | T/Т   | U/У   | V/Ж   | W/В   |
| 7   | X/Ь       | Y/Ы     | Z/З     | `[`   | `\`   | `]`   | `'`   | SPACE |

Row 0 is the non-alphanumeric "command" row. The real RK86 has only
**four function keys** (Ф1..Ф4); the rest of row 0 hosts ↖
(home-cursor), СТР (clear-screen) and АР2 (starts the monitor's
`ESC Y y x` cursor-positioning sequence). Letter cells show the two
glyphs sharing that keycap, `LAT/РУС`. Row 3 bit 2 and row 4 bit 0
are the two non-letter keycaps that swap glyphs with РУС/ЛАТ:
`*`↔`:` and `Ю`↔`@`.

Row 1 has the control-code keys; reading it with `FDh` on port A
gives back these codes:

| Bit | Key          | Code |
|-----|--------------|------|
| 0   | TAB          | 09h  |
| 1   | LF           | 0Ah  |
| 2   | CR (Enter)   | 0Dh  |
| 3   | DEL          | 7Fh  |
| 4   | Left arrow   | 08h  |
| 5   | Up arrow     | 19h  |
| 6   | Right arrow  | 18h  |
| 7   | Down arrow   | 1Ah  |

## Key codes returned by `getc` / `kbhit`

`getc` (F803h) blocks until a key is pressed and returns:

| Code       | Key                                                   |
|------------|-------------------------------------------------------|
| 00h        | Ctrl-@ (NUL) — used as F4 in some programs            |
| 01h, 02h   | Ctrl-A / Ctrl-B — extra function-key slots            |
| 03h        | Ctrl-C — monitor programs treat it as "reset"         |
| 08h        | Cursor left / BS                                      |
| 09h        | Tab                                                   |
| 0Ah / 0Dh  | LF / CR (Enter)                                       |
| 18h        | Cursor right                                          |
| 19h        | Cursor up                                             |
| 1Ah        | Cursor down                                           |
| 20h–7Fh    | Printable character (Latin or Cyrillic per РУС/ЛАТ)   |

`kbhit` (F812h) is the non-blocking variant — returns 00h if
nothing is pressed, otherwise the key code. Used by games that
need to keep simulating while waiting on input.

`scan_kbd` (F81Bh) returns FFh for "no key", FEh for the РУС/ЛАТ
toggle alone, or the raw key code. Programs that need to know
about РУС/ЛАТ presses (rare) use this.

## Common patterns

### Cursor key dispatch

```asm
        call getc
        cpi  08h
        jz   move_left
        cpi  18h
        jz   move_right
        cpi  19h
        jz   move_up
        cpi  1Ah
        jz   move_down
```

Bytes `FE 08 / FE 18 / FE 19 / FE 1A` clustered in code is almost
always cursor-key handling.

### Ctrl-C exits

```asm
        call getc
        cpi  03h
        jz   0F800h             ; cold reset on Ctrl-C
```

### Polling without blocking

```asm
poll:   call kbhit              ; or scan_kbd
        ora  a
        jz   no_key             ; (or `cpi 0FFh / jz no_key` for scan_kbd)
        ; ... handle key ...
no_key: ; ... continue simulating ...
```

## Emulator key remapping

The various RK86 emulators remap modern PC keys onto this matrix —
e.g. PC `F5..F9` cover row 0's АР2 / Ф-keys / home / СТР, PC `F10`
toggles РУС/ЛАТ. Those are emulator conveniences, not RK86 hardware.
