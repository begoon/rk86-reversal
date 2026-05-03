# RK86 idioms cookbook

Patterns you'll meet in almost every game and many system programs.
Recognising them shortcuts hours of analysis.

## Stack init + return-to-monitor

```asm
        org  3000h
        lxi  sp, 75FFh          ; stack at top of user RAM
        ...
        jmp  0F86Ch             ; warm restart (back to prompt)
```

`lxi sp, 75FFh` (bytes `31 FF 75`) is the universal stack init.
`jmp 0F86Ch` is "exit cleanly to monitor". Sometimes `jmp 0F800h`
for cold restart.

## Clear screen + position cursor

```asm
        mvi  c, 1Fh             ; 1Fh = clear-screen + home
        call 0F809h             ; putc

        mvi  c, 1Bh             ; ESC
        call 0F809h
        mvi  c, 'Y'
        call 0F809h
        mvi  c, row + 20h
        call 0F809h
        mvi  c, col + 20h
        call 0F809h
```

Bytes `0E 1F CD 09 F8` ≡ "clear screen". `0E 1B CD 09 F8 0E 59 CD 09
F8 0E rr CD 09 F8 0E cc CD 09 F8` ≡ "ESC-Y position to (rr-20h,
cc-20h)".

## Print zero-terminated string

```asm
        lxi  h, msg
        call 0F818h             ; puts

msg:    db   'hello, world', 0Dh, 0Ah, 0
```

`puts` reads from `(HL)` until `00h`. Newlines are CR+LF (`0Dh, 0Ah`).

## Direct video write

```asm
        lhld 7600h              ; HL = current cursor address
        mvi  m, 17h             ; 17h = full block
```

Or compute video address from (row, col):

```asm
        ; addr = 76D0h + row*78 + col
        ; row 3 col 8 = 77C2h (top-left of default text window)
```

Bytes `2A 00 76` ≡ `lhld 7600h` (read cursor pos).

## Video-row LUT

For sprite plotters that need fast row-address lookup:

```asm
row_addr:
        dw   77C2h, 7810h, 785Eh, 78ACh, 78FAh    ; rows 0..4
        dw   7948h, 7996h, 79E4h, 7A32h, 7A80h    ; rows 5..9
        dw   7ACEh, 7B1Ch, 7B6Ah, 7BB8h, 7C06h    ; rows 10..14
        dw   7C54h, 7CA2h, 7CF0h, 7D3Eh, 7D8Ch    ; rows 15..19
        dw   7DDAh, 7E28h, 7E76h, 7EC4h, 7F12h    ; rows 20..24
```

Stride is 78 (one screen row). Base 77C2h = row 3 col 8 (top-left of
the monitor's default text window). Sometimes the table starts at
76D0h (row 0 col 0) instead.

Recognising signature: a contiguous block of 50 bytes (25 entries)
where each pair forms an LE address in 76D0h..7FF3h with constant
stride 78.

## 2x2 quadrant graphics bitmask

Real RK86 has no bitmap graphics — but each character cell can show
one of four "quadrant" glyphs:

| Code | Glyph | Quadrant       |
|------|-------|----------------|
| 01h  | ▘     | top-left       |
| 02h  | ▝     | top-right      |
| 10h  | ▖     | bottom-left    |
| 04h  | ▗     | bottom-right   |

Plotters use a 4-byte LUT indexed by `(y%2)*2 + (x%2)`:

```asm
quad_mask:
        db   01h, 02h, 10h, 04h
```

The plot routine ORs the right mask into the existing cell to set
one quadrant pixel. Combined with the row-address LUT this gives
pseudo-bitmap graphics at 128 × 50 pseudo-pixels in a 64 × 25 char
window.

Recognising signature: any 4-byte sequence `01 02 10 04` near a
sprite-plot routine.

## EI / DI sound

The RK86 has no sound chip. Tone is produced by toggling port-C bit-3
of the tape PPI (A002h) at audio frequency. The trick: emulators
detect the rate of `EI`/`DI` instruction pairs and synthesise a
square wave from that.

```asm
tone_short:
        push b
        mvi  b, 1Ch             ; period (self-modified)
loop:   mov  c, b
        ei
.on:    dcr  c
        jnz  .on
        mov  c, b
        di
.off:   dcr  c
        jnz  .off
        dcr  b
        jnz  loop
        pop  b
        ret
```

Frequency = `1.78 MHz / (2 × period × 4 cycles_per_dcr)`. Smaller
period byte = higher pitch. Period = `30h` is near-silent for game
purposes ("silent tone" idiom — sometimes used as a delay).

Recognising signature: `EI` and `DI` interleaved in a tight loop with
`dcr` counters. No real interrupt handler is installed.

### Noise burst (explosion)

A variant drives `EI`/`DI` by random thresholds — the period changes
every loop, producing white noise:

```asm
noise_burst:
        push psw
        push b
        lxi  b, 00C0h           ; total iteration count
.loop:  call rand
        cpi  80h
        jnc  .skip_on
        ei
.skip_on:
        dcx  b
        call rand
        cpi  7Fh
        jnc  .skip_off
        di
.skip_off:
        mov  a, b
        ora  c
        jnz  .loop
        di
        pop  b
        pop  psw
        ret
```

Used as crash / explosion sound effect.

## Self-modifying immediate

Patches a live instruction's operand to vary behaviour at runtime
without spending a RAM byte:

```asm
tone_period:                    ; offset 31D0h
        mvi  b, 1Ch             ; period — self-mod target at +1

; elsewhere:
        mvi  a, 30h
        sta  tone_period + 1    ; change the period
```

The label sits on the *opcode byte*; the immediate is at `label+1`.
This convention keeps the original `mvi b, 1Ch` instruction readable
without splitting it into raw `db`s.

Recognising signature: `sta <addr>` where `<addr>` is the immediate
of a nearby `mvi` / `lxi` / `jmp` instruction. Common targets:
- `mvi <reg>, imm` — patches a single byte (the immediate).
- `lxi <rp>, imm16` — patches 2 bytes.
- `jmp <addr>` — patches the jump target (jump-table-as-state).

## 16-bit LFSR pseudo-random

```asm
rand:
        push h
        push b
        lhld var_state          ; HL = state
        mov  a, h
        ani  0C0h
        mov  b, a
        ral
        xra  b
        ani  80h                ; A = feedback bit
        dad  h                  ; HL <<= 1
        jz   .no_inj
        inx  h                  ; inject feedback
        inx  h
.no_inj:
        shld var_state
        mov  a, h               ; output = high byte
        pop  b
        pop  h
        ret
```

Clobbers A; preserves everything else. The output byte is HL's high
half *after* the shift, so consecutive calls produce a related
sequence — usable for game logic but not crypto.

Pair with a "rand below N" wrapper that masks down to a usable bit
width:

```asm
rand_below:                     ; in: C = bits to strip from top
        call rand
.loop:  stc
        cmc
        rar                     ; A >>= 1, MSB cleared
        dcr  c
        jnz  .loop
        ret
```

## Actor / script table walker

A pointer to "current entry" advances by a fixed stride each frame.
The first byte of each entry dispatches: `00h`=skip, `FFh`=end,
anything else=process.

```asm
        lhld scan_start         ; reset to head each frame
loop:   shld scan_cursor
        mov  a, m
        cpi  0FFh
        jz   done               ; FFh terminator
        ora  a
        jz   advance            ; 00h = skip
        ; ... process entry, fields at [HL+1..HL+19] ...
advance:
        lhld scan_cursor
        lxi  d, 0014h           ; +20 stride
        dad  d
        jmp  loop
done:   ret
```

Common entry layouts (all 8080 game tables I've seen use one of
these):
- 8-byte: type, x, y, sprite_lo, sprite_hi, dx, dy, frame
- 16-byte: above + animation timer + bounds
- 20-byte: above + previous-position cache for erase

Recognising signature: `lxi d, 0008h | 0010h | 0014h ; dad d` after
loading the scan pointer.

## Russian-as-Latin strings

Cyrillic at codes 60h..7Fh (KOI-7 N2). Programmers wrote Russian by
typing on a Latin keyboard with the right glyph mapping:

| Latin source | Cyrillic glyph |
|--------------|----------------|
| `` ` ``      | Ю              |
| `a`          | А              |
| `b`          | Б              |
| `c`          | Ц              |
| `d`          | Д              |
| `e`          | Е              |
| `f`          | Ф              |
| `g`          | Г              |
| `h`          | Х              |
| `i`          | И              |
| `j`          | Й              |
| `k`          | К              |
| `l`          | Л              |
| `m`          | М              |
| `n`          | Н              |
| `o`          | О              |
| `p`          | П              |
| `q`          | Я              |
| `r`          | Р              |
| `s`          | С              |
| `t`          | Т              |
| `u`          | У              |
| `v`          | Ж              |
| `w`          | В              |
| `x`          | Ь              |
| `y`          | Ы              |
| `z`          | З              |
| `{`          | Ш              |
| `|`          | Э              |
| `}`          | Щ              |
| `~`          | Ч              |

So bytes `70 77 6F` = `p w o` = **П В О** ("PVO" — Air Defence).

Decoder one-liner (Python):

```python
RU = "ЮАБЦДЕФГХИЙКЛМНОПЯРСТУЖВЬЫЗШЭЩЧ"
def decode(b): return ''.join(
    RU[c - 0x60] if 0x60 <= c <= 0x7E else chr(c) for c in b)
```

## Tape I/O

```asm
        ; Save HL..DE to tape with checksum:
        lxi  h, start
        lxi  d, end
        call 0F827h             ; outblock

        ; Read a block from tape (uses block's own header):
        lxi  h, 0               ; 0 = use header's start_addr
        call 0F824h             ; inpblock
        ; CY set on checksum mismatch
```

Bytes `CD 24 F8` ≡ `call inpblock`, `CD 27 F8` ≡ `call outblock`.

## Reset / Ctrl-C handling

```asm
        call 0F803h             ; getc
        cpi  03h                ; Ctrl-C
        jz   0F800h             ; cold restart
```

The `cpi 03h / jz F800h` pair is the canonical "Ctrl-C exits".
Programs without it can't be exited cleanly from the keyboard.

## Frequently-seen byte sequences

| Bytes                          | Meaning                                  |
|--------------------------------|------------------------------------------|
| `31 FF 75`                     | `lxi sp, 75FFh` — stack init             |
| `0E 1F CD 09 F8`               | clear screen                             |
| `0E 1B CD 09 F8 0E 59 ...`     | start of ESC-Y cursor positioning        |
| `2A 00 76`                     | `lhld 7600h` — read cursor pos           |
| `3A 06 76`                     | `lda 7606h` — read РУС/ЛАТ flag          |
| `CD 03 F8`                     | `call getc`                              |
| `CD 09 F8`                     | `call putc`                              |
| `CD 18 F8`                     | `call puts`                              |
| `CD 1B F8`                     | `call scan_kbd`                          |
| `CD 24 F8`                     | `call inpblock`                          |
| `CD 27 F8`                     | `call outblock`                          |
| `C3 6C F8`                     | `jmp F86Ch` — back to monitor prompt     |
| `C3 00 F8`                     | `jmp F800h` — cold reset                 |
| `01 02 10 04`                  | quadrant bitmask (▘▝▖▗)                  |
| `00 4D 1D 99 93 ... 27`        | manual VG75 video reinit                 |
| `FE 03 CA 00 F8`               | "Ctrl-C exits" check                     |
