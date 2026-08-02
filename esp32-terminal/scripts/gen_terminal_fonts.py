#!/usr/bin/env python3
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


FONTS = [
    ("Spleen 5x8", "FONT_SPLEEN_5X8", "/tmp/flux-fonts/spleen-5x8.bdf"),
    ("Spleen 6x12", "FONT_SPLEEN_6X12", "/tmp/flux-fonts/spleen-6x12.bdf"),
    ("Spleen 8x16", "FONT_SPLEEN_8X16", "/tmp/flux-fonts/spleen-8x16.bdf"),
    ("Terminus 6x12", "FONT_TERMINUS_6X12", "/tmp/flux-fonts/ter-u12n.bdf"),
    ("Terminus 8x16", "FONT_TERMINUS_8X16", "/tmp/flux-fonts/ter-u16n.bdf"),
    ("Tamzen 7x14", "FONT_TAMZEN_7X14", "/tmp/flux-fonts/tamzen-7x14.bdf"),
    ("Tamzen 8x15", "FONT_TAMZEN_8X15", "/tmp/flux-fonts/tamzen-8x15.bdf"),
    ("Tamzen 8x16", "FONT_TAMZEN_8X16", "/tmp/flux-fonts/bitmap-fonts/bitmap/tamzen-font/bdf/Tamzen8x16r.bdf"),
    ("Tamzen 10x20", "FONT_TAMZEN_10X20", "/tmp/flux-fonts/bitmap-fonts/bitmap/tamzen-font/bdf/Tamzen10x20r.bdf"),
    ("Tamzen Bold 10x20", "FONT_TAMZEN_BOLD_10X20", "/tmp/flux-fonts/bitmap-fonts/bitmap/tamzen-font/bdf/Tamzen10x20b.bdf"),
    ("Scientifica 5x12", "FONT_SCIENTIFICA_5X12", "/tmp/flux-fonts/bitmap-fonts/bitmap/scientifica/scientifica-11.bdf"),
    ("Scientifica Bold 5x12", "FONT_SCIENTIFICA_BOLD_5X12", "/tmp/flux-fonts/bitmap-fonts/bitmap/scientifica/scientificaBold-11.bdf"),
    ("Cherry 7x13", "FONT_CHERRY_7X13", "/tmp/flux-fonts/bitmap-fonts/bitmap/cherry/cherry-13-r.bdf"),
    ("Cherry 6x11", "FONT_CHERRY_6X11", "/tmp/flux-fonts/bitmap-fonts/bitmap/cherry/cherry-11-r.bdf"),
    ("MonteCarlo 6x11", "FONT_MONTECARLO_6X11", "/tmp/flux-fonts/bitmap-fonts/bitmap/montecarlo/bdf/MonteCarloMedium.bdf"),
    ("MonteCarlo Bold 6x11", "FONT_MONTECARLO_BOLD_6X11", "/tmp/flux-fonts/bitmap-fonts/bitmap/montecarlo/bdf/MonteCarloBold.bdf"),
    ("ProFont 6x12", "FONT_PROFONT_6X12", "/tmp/flux-fonts/bitmap-fonts/bitmap/orp-font/bdf/profont.bdf"),
    ("Orp Book 6x12", "FONT_ORP_BOOK_6X12", "/tmp/flux-fonts/bitmap-fonts/bitmap/orp-font/bdf/orp-book.bdf"),
    ("Orp Medium 6x12", "FONT_ORP_MEDIUM_6X12", "/tmp/flux-fonts/bitmap-fonts/bitmap/orp-font/bdf/orp-medium.bdf"),
    ("Zevv Peep 8x16", "FONT_ZEVV_PEEP_8X16", "/tmp/flux-fonts/bitmap-fonts/bitmap/zevv-peep/zevv-peep-iso8859-1-08x16.bdf"),
    ("Zevv Peep 10x20", "FONT_ZEVV_PEEP_10X20", "/tmp/flux-fonts/bitmap-fonts/bitmap/zevv-peep/zevv-peep-iso8859-1-10x20.bdf"),
    ("Haxor Medium 9x15", "FONT_HAXOR_MEDIUM_9X15", "/tmp/flux-fonts/bitmap-fonts/bitmap/haxor/HaxorMedium-13.bdf"),
    ("Haxor Medium 8x14", "FONT_HAXOR_MEDIUM_8X14", "/tmp/flux-fonts/bitmap-fonts/bitmap/haxor/HaxorMedium-12.bdf"),
    ("Haxor Narrow 9x21", "FONT_HAXOR_NARROW_9X21", "/tmp/flux-fonts/bitmap-fonts/bitmap/haxor/HaxorNarrow-16.bdf"),
    ("Haxor Narrow 8x17", "FONT_HAXOR_NARROW_8X17", "/tmp/flux-fonts/bitmap-fonts/bitmap/haxor/HaxorNarrow-15.bdf"),
    ("Haxor Narrow 9x21 Alt", "FONT_HAXOR_NARROW_ALT_9X21", "/tmp/flux-fonts/bitmap-fonts/bitmap/haxor/HaxorNarrow-17.bdf"),
    ("Envypn Extended 7x15", "FONT_ENVYPN_EXTENDED_7X15", "/tmp/flux-fonts/bitmap-fonts/bitmap/envypn-font/envypn7x15e.bdf"),
    ("CtrlD Fixed 8x16", "FONT_CTRLD_FIXED_8X16", "/tmp/flux-fonts/bitmap-fonts/bitmap/ctrld-font/ctrld-fixed-16r.bdf"),
    ("Artwiz Cure 6x10", "FONT_ARTWIZ_CURE_6X10", "/tmp/flux-fonts/bitmap-fonts/bitmap/artwiz/bdf/cure.bdf"),
    ("Artwiz Drift 6x11", "FONT_ARTWIZ_DRIFT_6X11", "/tmp/flux-fonts/bitmap-fonts/bitmap/artwiz/bdf/drift.bdf"),
    ("Artwiz Edges 5x10", "FONT_ARTWIZ_EDGES_5X10", "/tmp/flux-fonts/bitmap-fonts/bitmap/artwiz/bdf/edges.bdf"),
    ("Artwiz Lime 5x10", "FONT_ARTWIZ_LIME_5X10", "/tmp/flux-fonts/bitmap-fonts/bitmap/artwiz/bdf/lime.bdf"),
    ("Artwiz Gelly 9x9", "FONT_ARTWIZ_GELLY_9X9", "/tmp/flux-fonts/bitmap-fonts/bitmap/artwiz/bdf/gelly.bdf"),
    ("Bitocra 7x13", "FONT_BITOCRA_7X13", "/tmp/flux-fonts/bitmap-fonts/bitmap/bitocra/bitocra-13.bdf"),
    ("5th Element 4x5", "FONT_5TH_ELEMENT_4X5", "/tmp/flux-fonts/bitmap-fonts/bitmap/bitocra/5thElement.bdf"),
    ("Boxxy 6x14", "FONT_BOXXY_6X14", "/tmp/flux-fonts/bitmap-fonts/bitmap/boxxy/boxxy.bdf"),
    ("Dina Regular 8x16", "FONT_DINA_REGULAR_8X16", "/tmp/flux-fonts/bitmap-fonts/bitmap/dina/Dina_r400-10.bdf"),
    ("Gohufont 8x14", "FONT_GOHU_8X14", "/tmp/flux-fonts/bitmap-fonts/bitmap/gohufont/bdf/gohufont-14.bdf"),
    ("Cozette 6x13", "FONT_COZETTE_6X13", "/tmp/flux-fonts/cozette-release/cozette.bdf", (6, 13, 0, -3)),
    ("SQ 7x13", "FONT_SQ_7X13", "/tmp/flux-fonts/bitmap-fonts/bitmap/sq/sq.bdf"),
    ("Uushi 10x15", "FONT_UUSHI_10X15", "/tmp/flux-fonts/bitmap-fonts/bitmap/phallus/uushi.bdf"),
    ("Lemon 10x12", "FONT_LEMON_10X12", "/tmp/flux-fonts/bitmap-fonts/bitmap/phallus/lemon.bdf"),
    ("Dylex 10x20", "FONT_DYLEX_10X20", "/tmp/flux-fonts/bitmap-fonts/bitmap/dylex/10x20.bdf"),
    ("Dylex Bold 10x20", "FONT_DYLEX_BOLD_10X20", "/tmp/flux-fonts/bitmap-fonts/bitmap/dylex/10x20B.bdf"),
    ("Neep 10x20", "FONT_NEEP_10X20", "/tmp/flux-fonts/bitmap-fonts/bitmap/jmk-x11-fonts-3.0/neep-iso8859-1-10x20.bdf"),
    ("Neep Bold 10x20", "FONT_NEEP_BOLD_10X20", "/tmp/flux-fonts/bitmap-fonts/bitmap/jmk-x11-fonts-3.0/neep-iso8859-1-10x20-bold.bdf"),
    ("Gomme 10x20", "FONT_GOMME_10X20", "/tmp/flux-fonts/bitmap-fonts/bitmap/gomme/Gomme10x20n.bdf"),
]

OUTLINE_FONTS = [
    ("Radon Regular", "FONT_RADON_REGULAR_12X24", "/tmp/flux-outline-fonts/monaspace/Static Fonts/Monaspace Radon/MonaspaceRadon-Regular.otf", 19, 96),
    ("Radon Light", "FONT_RADON_LIGHT_12X24", "/tmp/flux-outline-fonts/monaspace/Static Fonts/Monaspace Radon/MonaspaceRadon-Light.otf", 19, 64),
    ("Radon Italic", "FONT_RADON_ITALIC_12X24", "/tmp/flux-outline-fonts/monaspace/Static Fonts/Monaspace Radon/MonaspaceRadon-Italic.otf", 19, 88),
    ("Radon Medium Italic", "FONT_RADON_MEDIUM_ITALIC_12X24", "/tmp/flux-outline-fonts/monaspace/Static Fonts/Monaspace Radon/MonaspaceRadon-MediumItalic.otf", 19, 112),
    ("Victor Regular", "FONT_VICTOR_REGULAR_12X24", "/tmp/flux-outline-fonts/victor/repo/src/assets/VictorMono-Regular.ttf", 20, 88),
    ("Victor Italic", "FONT_VICTOR_ITALIC_12X24", "/tmp/flux-outline-fonts/victor/repo/src/assets/VictorMono-Italic.ttf", 20, 88),
    ("Victor Oblique", "FONT_VICTOR_OBLIQUE_12X24", "/tmp/flux-outline-fonts/victor/repo/src/assets/VictorMono-Oblique.ttf", 20, 88),
    ("Recursive Casual", "FONT_RECURSIVE_CASUAL_12X24", "/tmp/flux-outline-fonts/recursive/ArrowType-Recursive-1.085/Recursive_Code/RecMonoCasual/RecMonoCasual-Regular-1.085.ttf", 19, 88),
    ("Recursive Casual Italic", "FONT_RECURSIVE_CASUAL_ITALIC_12X24", "/tmp/flux-outline-fonts/recursive/ArrowType-Recursive-1.085/Recursive_Code/RecMonoCasual/RecMonoCasual-Italic-1.085.ttf", 19, 88),
    ("Recursive Linear Italic", "FONT_RECURSIVE_LINEAR_ITALIC_12X24", "/tmp/flux-outline-fonts/recursive/ArrowType-Recursive-1.085/Recursive_Code/RecMonoLinear/RecMonoLinear-Italic-1.085.ttf", 19, 88),
]


def parse_bdf(path):
    text = Path(path).read_text(encoding="latin-1").splitlines()
    font_box = None
    glyphs = {}
    i = 0

    while i < len(text):
        line = text[i]
        if line.startswith("FONTBOUNDINGBOX "):
            _, w, h, x, y = line.split()[:5]
            font_box = (int(w), int(h), int(x), int(y))
            i += 1
            continue

        if not line.startswith("STARTCHAR "):
            i += 1
            continue

        encoding = None
        bbx = None
        bitmap = []
        i += 1
        while i < len(text) and not text[i].startswith("ENDCHAR"):
            line = text[i]
            if line.startswith("ENCODING "):
                encoding = int(line.split()[1])
            elif line.startswith("BBX "):
                _, w, h, x, y = line.split()[:5]
                bbx = (int(w), int(h), int(x), int(y))
            elif line == "BITMAP":
                i += 1
                while i < len(text) and re.fullmatch(r"[0-9A-Fa-f]+", text[i]):
                    bitmap.append(text[i])
                    i += 1
                continue
            i += 1

        if encoding is not None and bbx is not None and bitmap:
            glyphs[encoding] = (bbx, bitmap)
        i += 1

    if font_box is None:
        raise ValueError(f"{path}: missing FONTBOUNDINGBOX")
    return font_box, glyphs


def normalize_glyph(font_box, glyph):
    font_w, font_h, font_x, font_y = font_box
    row_bytes = (font_w + 7) // 8
    dest = [[0 for _ in range(font_w)] for _ in range(font_h)]
    if glyph is None:
        return [0] * (font_h * row_bytes)

    (gw, gh, gx, gy), rows = glyph
    global_top = font_y + font_h - 1
    for src_y, hex_row in enumerate(rows[:gh]):
        bits = int(hex_row, 16)
        bit_count = len(hex_row) * 4
        actual_y = gy + gh - 1 - src_y
        dest_y = global_top - actual_y
        if dest_y < 0 or dest_y >= font_h:
            continue
        for src_x in range(gw):
            if (bits & (1 << (bit_count - 1 - src_x))) == 0:
                continue
            actual_x = gx + src_x
            dest_x = actual_x - font_x
            if 0 <= dest_x < font_w:
                dest[dest_y][dest_x] = 1

    packed = []
    for row in dest:
        for byte in range(row_bytes):
            value = 0
            for bit in range(8):
                x = byte * 8 + bit
                if x < font_w and row[x]:
                    value |= 1 << (7 - bit)
            packed.append(value)
    return packed


def rasterize_outline_font(path, size, threshold, width=12, height=24):
    font = ImageFont.truetype(path, size=size)
    row_bytes = (width + 7) // 8
    packed = []
    for code in range(32, 127):
        ch = chr(code)
        image = Image.new("L", (width, height), 0)
        draw = ImageDraw.Draw(image)
        advance = font.getlength(ch)
        x = (width - advance) / 2
        draw.text((x, 0), ch, font=font, fill=255)
        pixels = image.load()
        for y in range(height):
            for byte in range(row_bytes):
                value = 0
                for bit in range(8):
                    px = byte * 8 + bit
                    if px < width and pixels[px, y] >= threshold:
                        value |= 1 << (7 - bit)
                packed.append(value)
    return packed


def c_array(values, indent="    "):
    lines = []
    for i in range(0, len(values), 12):
        chunk = values[i : i + 12]
        lines.append(indent + ", ".join(f"0x{v:02X}" for v in chunk) + ",")
    return "\n".join(lines)


def main():
    if len(sys.argv) != 2:
        print("usage: gen_terminal_fonts.py OUTPUT", file=sys.stderr)
        return 2

    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)

    blocks = [
        "#pragma once",
        "",
        "#include <stdint.h>",
        "",
        "typedef struct {",
        "    const char *name;",
        "    uint8_t width;",
        "    uint8_t height;",
        "    uint8_t row_bytes;",
        "    const uint8_t *glyphs;",
        "} TerminalFont;",
        "",
    ]

    font_defs = []
    for font_spec in FONTS:
        label, symbol, path = font_spec[:3]
        font_box, glyphs = parse_bdf(path)
        if len(font_spec) == 4:
            font_box = font_spec[3]
        font_w, font_h, _, _ = font_box
        row_bytes = (font_w + 7) // 8
        fallback = glyphs.get(ord("?"))
        packed = []
        for code in range(32, 127):
            glyph = glyphs.get(code, fallback)
            if code == 32 and glyphs.get(code) is None:
                glyph = None
            packed.extend(normalize_glyph(font_box, glyph))

        data_name = f"{symbol}_DATA"
        blocks.append(f"static const uint8_t {data_name}[] = {{")
        blocks.append(c_array(packed))
        blocks.append("};")
        blocks.append("")
        blocks.append(f"static const TerminalFont {symbol} = {{")
        blocks.append(f"    .name = \"{label}\",")
        blocks.append(f"    .width = {font_w},")
        blocks.append(f"    .height = {font_h},")
        blocks.append(f"    .row_bytes = {row_bytes},")
        blocks.append(f"    .glyphs = {data_name},")
        blocks.append("};")
        blocks.append("")
        font_defs.append(symbol)

    for label, symbol, path, size, threshold in OUTLINE_FONTS:
        font_w = 12
        font_h = 24
        row_bytes = 2
        packed = rasterize_outline_font(path, size, threshold, font_w, font_h)
        data_name = f"{symbol}_DATA"
        blocks.append(f"static const uint8_t {data_name}[] = {{")
        blocks.append(c_array(packed))
        blocks.append("};")
        blocks.append("")
        blocks.append(f"static const TerminalFont {symbol} = {{")
        blocks.append(f"    .name = \"{label}\",")
        blocks.append(f"    .width = {font_w},")
        blocks.append(f"    .height = {font_h},")
        blocks.append(f"    .row_bytes = {row_bytes},")
        blocks.append(f"    .glyphs = {data_name},")
        blocks.append("};")
        blocks.append("")
        font_defs.append(symbol)

    blocks.append(f"#define TERMINAL_FONT_COUNT {len(font_defs)}")
    out.write_text("\n".join(blocks) + "\n", encoding="ascii")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
