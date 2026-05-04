#!/usr/bin/env python3
"""Asset extractor — companion to the disassembly.

Once `<NAME>.asm` round-trips, the next thing every project wants is
"show me what the strings/levels/sprites in `<NAME>.bin` actually *say*".
This template gives you:

- `decode_rk86(bytes) -> str`              RK86 byte → display char
- `extract_zstring(bin, addr) -> bytes`    walk a 0-terminated string
- `render_screen(bytes) -> str`            replay a string with ESC-Y
                                           positioning into a 25×64 grid
- skeleton `extract_levels()` for record-stream level data

Customise the addresses near the bottom of the file for your project.
"""

from pathlib import Path

# -- project-local paths -----------------------------------------------------
ROOT = Path(__file__).resolve().parent
BIN  = (ROOT / "{NAME}.bin").read_bytes()         # adjust filename if needed
OUT  = ROOT / "extracted"


# -- RK86 character map ------------------------------------------------------
#
# Bytes 0x60..0x7E are Cyrillic uppercase reached via the Latin-keyboard
# layout (see references/video.md). 0x7F is a full block. 0x00..0x1F are
# block-graphic glyphs. Everything else 0x20..0x5F is plain ASCII.

CYRILLIC_60_7F = "ЮАБЦДЕФГХИЙКЛМНОПЯРСТУЖВЬЫЗШЭЩЧ█"   # exactly 32 chars

BLOCK_00_1F = {
    0x01: "▘", 0x02: "▝", 0x03: "▀", 0x04: "▗", 0x05: "▚", 0x06: "▐", 0x07: "▜",
    0x09: "✿", 0x0B: "↑", 0x0E: "◀", 0x0F: "▼",
    0x10: "▖", 0x11: "▌", 0x12: "▞", 0x13: "▛", 0x14: "▄", 0x15: "▙", 0x16: "▟",
    0x17: "█", 0x1B: "│", 0x1C: "─", 0x1D: "▶", 0x1E: "⌐",
}


def decode_rk86(b: int) -> str:
    """Render a single RK86 byte to its display glyph."""
    if b in BLOCK_00_1F:
        return BLOCK_00_1F[b]
    if 0x20 <= b < 0x60:
        return chr(b)
    if 0x60 <= b < 0x80:
        return CYRILLIC_60_7F[b - 0x60]
    return "·"


# -- string + screen helpers -------------------------------------------------

def extract_zstring(data: bytes, addr: int) -> bytes:
    """Walk from addr until the next 0 byte (inclusive)."""
    end = data.index(0, addr)
    return data[addr:end + 1]


def render_screen(raw: bytes, rows: int = 25, cols: int = 64) -> str:
    """Replay an RK86 byte stream with cursor controls into a text grid.

    Handles:
      0x1F            clear screen + home
      0x1B 0x59 r c   ESC-Y cursor positioning (r and c are biased by 0x20
                      when emitted by ROM puts; we strip the bias here)
      0x0D            CR (newline)
      0x00            terminator

    Other 0x00–0x1F bytes render via BLOCK_00_1F where defined.
    """
    grid = [[" "] * cols for _ in range(rows)]
    r = c = 0
    i = 0
    while i < len(raw):
        b = raw[i]
        if b == 0:
            break
        if b == 0x1F:
            r, c = 0, 0
            i += 1
        elif b == 0x1B and i + 3 < len(raw) and raw[i + 1] == 0x59:
            r = raw[i + 2] - 0x20
            c = raw[i + 3] - 0x20
            i += 4
        elif b == 0x0D:
            r += 1
            c = 0
            i += 1
        else:
            if 0 <= r < rows and 0 <= c < cols:
                grid[r][c] = decode_rk86(b)
            c += 1
            i += 1
    return "\n".join("".join(row).rstrip() for row in grid).rstrip("\n") + "\n"


def render_screen_raw(raw: bytes) -> list[str]:
    """Same string, but render control codes as readable annotations.

    Useful as a debug companion to render_screen — shows the structure
    of the string (where the cursor jumps, where strings break) which
    is invisible in the rendered grid.
    """
    out = []
    line = []
    i = 0
    while i < len(raw):
        b = raw[i]
        if b == 0:
            if line:
                out.append("".join(line))
            out.append("[END]")
            i += 1
            continue
        if b == 0x1F:
            if line:
                out.append("".join(line)); line = []
            out.append("[CLS]")
            i += 1
        elif b == 0x1B and i + 3 < len(raw) and raw[i + 1] == 0x59:
            if line:
                out.append("".join(line)); line = []
            r = raw[i + 2] - 0x20
            c = raw[i + 3] - 0x20
            out.append(f"[CURSOR row={r} col={c}]")
            i += 4
        elif b == 0x0D:
            line.append("\\r")
            i += 1
        elif b < 0x20:
            line.append(f"\\x{b:02x}")
            i += 1
        else:
            line.append(chr(b))
            i += 1
    return out


# -- record-stream level data -----------------------------------------------
#
# Stub: edit for your specific format. Below is the KLAD shape (5-byte
# records, type=0 terminates) — adjust record_size, terminator rule, and
# field interpretation for your game.

def extract_levels(level_pointers: list[int],
                   record_size: int = 5,
                   render_field_count: int = 5):
    """Walk each level's record stream and dump it as a text file.

    `level_pointers` is the list of absolute addresses (one per level)
    fetched from your game's level pointer table. record_size is the
    fixed stride. The default rule "first byte = 0 terminates" is what
    KLAD uses; replace as needed.
    """
    levels_dir = OUT / "levels"
    levels_dir.mkdir(parents=True, exist_ok=True)
    for n, ptr in enumerate(level_pointers):
        records = []
        i = ptr
        while True:
            rec = BIN[i:i + record_size]
            records.append(tuple(rec))
            if rec[0] == 0:
                break
            i += record_size
        lines = [f"# Level {n}  (data at 0x{ptr:04X}, "
                 f"{len(records)} records, "
                 f"{len(records) * record_size} bytes)\n"]
        for ridx, rec in enumerate(records):
            note = "  ; END" if rec[0] == 0 else ""
            params = " ".join(f"{b:3d}" for b in rec[:render_field_count])
            lines.append(f"  {ridx:3d}: {params}{note}\n")
        (levels_dir / f"level_{n:02d}.txt").write_text(
            "".join(lines), encoding="utf-8")


# -- main --------------------------------------------------------------------

def main():
    OUT.mkdir(exist_ok=True)

    # 1) Banner / instructions strings.
    #    Edit the address (and add more entries) for your project:
    BANNERS = {
        "intro": 0x1612,         # example
    }
    for name, addr in BANNERS.items():
        s = extract_zstring(BIN, addr)
        (OUT / f"{name}.screen.txt").write_text(
            render_screen(s), encoding="utf-8")
        (OUT / f"{name}.raw.txt").write_text(
            "\n".join(render_screen_raw(s)) + "\n", encoding="utf-8")
        print(f"wrote {name}.screen.txt + {name}.raw.txt ({len(s)} bytes)")

    # 2) Level data.
    #    Replace this with your level pointer table base + count, e.g.:
    #
    #    pointers = []
    #    for n in range(NUM_LEVELS):
    #        pointers.append(BIN[TBL_BASE + n*2] |
    #                        (BIN[TBL_BASE + n*2 + 1] << 8))
    #    extract_levels(pointers)
    #
    # Or comment out if your project doesn't have level data.
    pass


if __name__ == "__main__":
    main()
