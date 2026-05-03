# Video memory and character set

## Layout

```text
rows 0..29  ×  78 columns per row  =  2340 bytes at 76D0h

video address(y, x) = 76D0h + y*78 + x
```

Each byte is a **character code**, not a pixel pattern — the ВГ75
CRT controller fetches the glyph from the character-generator ROM.
The default text window used by the monitor covers **columns 8..71,
rows 3..27** (64 × 25). Its top-left is at `77C2h = 76D0h + 3*78 +
8`. Programs typically use this window's coordinates (so y=0
means screen row 3) for compatibility.

## CRT controller (К580ВГ75 at C000h)

| Addr  | Role                                   |
|-------|----------------------------------------|
| C000h | Parameter / data register              |
| C001h | Command register (W) / status (R)      |

After a reset the screen is blank until the CRT is reprogrammed.
Call `F82Dh` (monitor `video`) to reinitialise it; cold start does
this automatically. The byte sequence the monitor emits is:

| Write              | Decodes as                                               |
|--------------------|----------------------------------------------------------|
| `C001h ← 00h`      | **Reset** command — 4 parameter bytes follow on C000h    |
| `C000h ← 4Dh`      | SCN1: 78 characters per row (H=77, no row spacing)       |
| `C000h ← 1Dh`      | SCN2: 30 rows per frame (V=29, VR=0)                     |
| `C000h ← 99h`      | SCN3: 10 scan lines per char row, underline at line 9    |
| `C000h ← 93h`      | SCN4: line-counter mode + blinking full-block cursor     |
| `C001h ← 27h`      | **Start Display** command — DMA burst/spacing parameters |

Seeing the raw pattern `00 4D 1D 99 93 … 27` in a binary is almost
always a manual video reinit. Cursor blink is hardware-driven at
**500 ms** period — programs can't change the rate.

## Character set

One byte per cell, **KOI-7 N2** — the 7-bit Soviet standard that
KOI-8 is the 8-bit superset of. Russian uppercase lives at 60h–7Fh
(KOI-7 N2's Cyrillic half); the same letters appear at E0h–FFh in
KOI-8. Converting between them is a bit-7 flip: `koi8 = koi7 | 80h`.

On the RK86, codes 80h–FFh select the **inverse-video** copy of the
glyph at the corresponding 00h–7Fh slot, so strings are always
written in the 60h–7Fh range; you can't have inverse-video Cyrillic
text using just byte values.

| Range     | Contents                                                 |
|-----------|----------------------------------------------------------|
| 00h–1Fh   | Block/line graphics and arrows (many cells render blank) |
| 20h–5Fh   | Standard ASCII                                           |
| 60h–7Fh   | Cyrillic uppercase (Latin → Russian mapping)             |
| 80h–FFh   | Inverse video of 00h–7Fh                                 |

### Block graphics (00h–1Fh)

Many codes in this range render as a blank cell; the listed ones
are the useful glyphs:

| Hex  | Glyph | Meaning                                                |
|------|-------|--------------------------------------------------------|
| 01h  | ▘     | Top-left quadrant                                      |
| 02h  | ▝     | Top-right quadrant                                     |
| 03h  | ▀     | Top half                                               |
| 04h  | ▗     | Bottom-right quadrant                                  |
| 05h  | ▚     | Diagonal (top-left + bottom-right)                     |
| 06h  | ▐     | Right half                                             |
| 07h  | ▜     | 3/4 block (also beep when passed to `putc`)            |
| 09h  | ✿     | Flower                                                 |
| 0Bh  | ↑     | Arrow up                                               |
| 0Eh  | ◀     | Arrow left                                             |
| 0Fh  | ▼     | Arrow down                                             |
| 10h  | ▖     | Bottom-left quadrant                                   |
| 11h  | ▌     | Left half                                              |
| 12h  | ▞     | Diagonal (top-right + bottom-left)                     |
| 13h  | ▛     | 3/4 block                                              |
| 14h  | ▄     | Bottom half                                            |
| 15h  | ▙     | 3/4 block                                              |
| 16h  | ▟     | 3/4 block                                              |
| 17h  | █     | Full block                                             |
| 1Bh  | │     | Vertical line (also ESC when passed to `putc`)         |
| 1Ch  | ─     | Horizontal line                                        |
| 1Dh  | ▶     | Arrow right                                            |
| 1Eh  | ⌐     | Connector                                              |
| 7Fh  | █     | Full block (shares glyph with 17h)                     |

Codes 00h, 08h, 0Ah, 0Ch, 0Dh, 18h, 19h, 1Ah, 1Fh render as blank
cells when written directly to video RAM — `putc` treats them as
control codes instead.

### Cyrillic row (60h–7Fh)

As typed from a Latin keyboard, the way it appears in source
strings:

```text
` a b c d e f g h i j k l m n o p q r s t u v w x y z { | } ~
Ю А Б Ц Д Е Ф Г Х И Й К Л М Н О П Я Р С Т У Ж В Ь Ы З Ш Э Щ Ч
```

So `pozdrawlq\` s pobedoj` = "ПОЗДРАВЛЯЮ С ПОБЕДОЙ" and
`prigotowxtesx` = "ПРИГОТОВЬТЕСЬ".

A fuller glyph table lives at
<https://github.com/begoon/lestnica-i8080/blob/main/info/rk86-charmap.md>
and bitmap dumps of the 6×8 character ROM at
<https://github.com/begoon/rk86-font/>.

### Full 16×16 table (00h–7Fh; 80h–FFh are inverse-video copies)

|      | 0   | 1   | 2   | 3   | 4   | 5   | 6   | 7   | 8   | 9   | A   | B   | C   | D   | E   | F   |
|------|-----|-----|-----|-----|-----|-----|-----|-----|-----|-----|-----|-----|-----|-----|-----|-----|
| 0x0_ |     | ▘   | ▝   | ▀   | ▗   | ▚   | ▐   | ▜   |     | ✿   |     | ↑   |     |     | ◀   | ▼   |
| 0x1_ | ▖   | ▌   | ▞   | ▛   | ▄   | ▙   | ▟   | █   |     |     |     | │   | ─   | ▶   | ⌐   |     |
| 0x2_ |     | !   | "   | #   | $   | %   | &   | '   | (   | )   | *   | +   | ,   | -   | .   | /   |
| 0x3_ | 0   | 1   | 2   | 3   | 4   | 5   | 6   | 7   | 8   | 9   | :   | ;   | <   | =   | >   | ?   |
| 0x4_ | @   | A   | B   | C   | D   | E   | F   | G   | H   | I   | J   | K   | L   | M   | N   | O   |
| 0x5_ | P   | Q   | R   | S   | T   | U   | V   | W   | X   | Y   | Z   | [   | \   | ]   | ^   | _   |
| 0x6_ | Ю   | А   | Б   | Ц   | Д   | Е   | Ф   | Г   | Х   | И   | Й   | К   | Л   | М   | Н   | О   |
| 0x7_ | П   | Я   | Р   | С   | Т   | У   | Ж   | В   | Ь   | Ы   | З   | Ш   | Э   | Щ   | Ч   | █   |

## Control codes (handled by `putc`)

| Code | Effect                                          |
|------|-------------------------------------------------|
| 07h  | Beep (tone duration from B/C at routine entry)  |
| 08h  | Cursor left                                     |
| 0Ah  | Line feed                                       |
| 0Ch  | Home cursor                                     |
| 0Dh  | Carriage return                                 |
| 18h  | Cursor right                                    |
| 19h  | Cursor up                                       |
| 1Ah  | Cursor down                                     |
| 1Bh  | Start of escape sequence (only ESC-Y honored)   |
| 1Fh  | Clear screen + home cursor                      |

## ESC-Y cursor positioning

The only escape sequence honored is `ESC Y y x`, where `y` and `x`
are the target row and column **biased by +20h**. The bias makes the
parameter bytes printable, which sidesteps the control-code logic.

```asm
        mvi  c, 1Bh             ; ESC
        call 0F809h
        mvi  c, 'Y'             ; 59h
        call 0F809h
        mvi  c, 5 + 20h         ; row 5
        call 0F809h
        mvi  c, 10 + 20h        ; col 10
        call 0F809h
```

`y = 0` is the top of the *default text window* (screen row 3), not
the absolute top of video RAM. Coordinates wrap.

Newline in strings is CR+LF: the two bytes `0Dh, 0Ah`.

## Direct video write

For speed, programs often bypass `putc` entirely:

```asm
        lhld 7600h              ; HL = current cursor address
        mvi  m, 17h             ; 17h = full block
        ; cursor address NOT updated — manually advance HL or
        ; follow with putc / ESC-Y to keep monitor in sync.
```

Common patterns when writing direct:
- `lxi h, <video_addr> ; mvi m, <char>` — single cell.
- `lxi h, <video_addr> ; lxi b, <count> ; mvi m, <char> ;
  inx h ; dcx b ; <test BC>` — line of identical chars.
- Video-row LUT (see [playbook/idioms.md](../playbook/idioms.md))
  to skip the y\*78 multiply for arbitrary y.
