#!/usr/bin/env python3
import argparse
import base64
import hashlib
import json
import mimetypes
import os
import re
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlparse
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
CACHE = ROOT / "cache"
FONT_CACHE = CACHE / "fonts"
BOARD_URL = os.environ.get("FLUXTERM_URL", "http://192.168.1.11")
BOARD_AUTH = base64.b64encode(b"flux:fluxos43").decode("ascii")
GLYPH_BYTES = 95 * 24 * 2
FONT_LOCK = threading.Lock()


def local_entry(font_id, family, variant, source, tags, size=19, threshold=88):
    return {
        "id": font_id,
        "family": family,
        "variant": variant,
        "source": "local",
        "path": source,
        "tags": tags,
        "size": size,
        "threshold": threshold,
    }


LOCAL_FONTS = []
for family in ("Argon", "Krypton", "Neon", "Radon", "Xenon"):
    compact = family.lower()
    folder = f"/tmp/flux-outline-fonts/monaspace/Static Fonts/Monaspace {family}"
    stem = f"Monaspace{family}"
    family_tags = {
        "Argon": ["modern", "humanist"],
        "Krypton": ["artistic", "mechanical"],
        "Neon": ["clean", "terminal"],
        "Radon": ["artistic", "handwritten"],
        "Xenon": ["artistic", "slab"],
    }[family]
    for variant, suffix, threshold in (
        ("Regular", "Regular", 92),
        ("Light", "Light", 62),
        ("Italic", "Italic", 88),
        ("Wide", "WideRegular", 92),
    ):
        LOCAL_FONTS.append(local_entry(
            f"monaspace-{compact}-{variant.lower()}", f"Monaspace {family}", variant,
            f"{folder}/{stem}-{suffix}.otf", family_tags, 19, threshold,
        ))

recursive_root = "/tmp/flux-outline-fonts/recursive/ArrowType-Recursive-1.085/Recursive_Code"
for cut, variants, tags in (
    ("Casual", ("Regular", "Italic", "BoldItalic"), ["artistic", "handwritten"]),
    ("Semicasual", ("Regular", "Italic"), ["artistic", "soft"]),
    ("Duotone", ("Regular", "Italic"), ["experimental", "terminal"]),
    ("Linear", ("Regular", "Italic"), ["clean", "terminal"]),
):
    folder = f"{recursive_root}/RecMono{cut}"
    for variant in variants:
        display = "Bold Italic" if variant == "BoldItalic" else variant
        threshold = 128 if variant == "BoldItalic" else 88
        LOCAL_FONTS.append(local_entry(
            f"recursive-{cut.lower()}-{variant.lower()}", f"Recursive {cut}", display,
            f"{folder}/RecMono{cut}-{variant}-1.085.ttf", tags, 19, threshold,
        ))

victor_root = "/tmp/flux-outline-fonts/victor/repo/src/assets"
for variant in ("Regular", "Italic", "Oblique"):
    LOCAL_FONTS.append(local_entry(
        f"victor-{variant.lower()}", "Victor Mono", variant,
        f"{victor_root}/VictorMono-{variant}.ttf",
        ["artistic", "cursive"] if variant != "Regular" else ["clean", "terminal"],
        20, 88,
    ))


def google_entry(family, variant="Regular", weight=400, tags=None):
    italic = "Italic" in variant
    font_id = re.sub(r"[^a-z0-9]+", "-", f"{family}-{variant}-{weight}".lower()).strip("-")
    return {
        "id": font_id,
        "family": family,
        "variant": variant,
        "source": "google",
        "weight": weight,
        "italic": italic,
        "tags": tags or ["terminal"],
        "size": 19,
        "threshold": 72 if weight <= 300 else 92 if weight <= 400 else 112,
    }


GOOGLE_FONTS = [
    google_entry("Space Mono", "Regular", 400, ["artistic", "retro"]),
    google_entry("Space Mono", "Italic", 400, ["artistic", "retro"]),
    google_entry("Space Mono", "Bold", 700, ["display", "retro"]),
    google_entry("Major Mono Display", tags=["display", "experimental"]),
    google_entry("Syne Mono", tags=["artistic", "display"]),
    google_entry("Xanh Mono", tags=["artistic", "serif"]),
    google_entry("Xanh Mono", "Italic", 400, ["artistic", "serif"]),
    google_entry("Nova Mono", tags=["artistic", "retro"]),
    google_entry("Azeret Mono", "Light", 300, ["modern", "soft"]),
    google_entry("Azeret Mono", "Regular", 400, ["modern", "terminal"]),
    google_entry("Azeret Mono", "SemiBold", 600, ["modern", "display"]),
    google_entry("Sono", "Light", 300, ["artistic", "soft"]),
    google_entry("Sono", "Regular", 400, ["artistic", "modern"]),
    google_entry("Fragment Mono", tags=["modern", "terminal"]),
    google_entry("Fragment Mono", "Italic", 400, ["modern", "artistic"]),
    google_entry("DM Mono", "Light", 300, ["soft", "terminal"]),
    google_entry("DM Mono", "Regular", 400, ["clean", "terminal"]),
    google_entry("DM Mono", "Italic", 400, ["artistic", "terminal"]),
    google_entry("Red Hat Mono", "Light", 300, ["soft", "modern"]),
    google_entry("Red Hat Mono", "Regular", 400, ["modern", "terminal"]),
    google_entry("IBM Plex Mono", "Light", 300, ["classic", "soft"]),
    google_entry("IBM Plex Mono", "Regular", 400, ["classic", "terminal"]),
    google_entry("IBM Plex Mono", "Italic", 400, ["classic", "artistic"]),
    google_entry("Inconsolata", "Light", 300, ["classic", "soft"]),
    google_entry("Inconsolata", "Regular", 400, ["classic", "terminal"]),
    google_entry("Fira Mono", "Regular", 400, ["classic", "terminal"]),
    google_entry("B612 Mono", "Regular", 400, ["technical", "terminal"]),
    google_entry("Cutive Mono", "Regular", 400, ["retro", "serif"]),
    google_entry("Courier Prime", "Regular", 400, ["retro", "serif"]),
    google_entry("Courier Prime", "Italic", 400, ["artistic", "serif"]),
    google_entry("Ubuntu Mono", "Regular", 400, ["classic", "soft"]),
    google_entry("Ubuntu Mono", "Italic", 400, ["classic", "artistic"]),
    google_entry("Roboto Mono", "Light", 300, ["clean", "soft"]),
    google_entry("Roboto Mono", "Regular", 400, ["clean", "terminal"]),
]

CATALOG = {entry["id"]: entry for entry in LOCAL_FONTS + GOOGLE_FONTS}


def public_entry(entry):
    return {key: entry[key] for key in ("id", "family", "variant", "source", "tags") if key in entry}


def run_curl(url, output=None):
    command = ["curl", "-L", "--fail", "--silent", "--show-error", "--retry", "3", "--max-time", "30", "-A", "Mozilla/5.0"]
    if output:
        command += ["--output", str(output)]
    command.append(url)
    result = subprocess.run(command, check=True, capture_output=True)
    return b"" if output else result.stdout


def build_local_assets():
    FONT_CACHE.mkdir(parents=True, exist_ok=True)
    subsetter = "/Library/Frameworks/Python.framework/Versions/3.9/bin/pyftsubset"
    missing = []
    for entry in LOCAL_FONTS:
        output = FONT_CACHE / f"{entry['id']}.woff2"
        if output.exists():
            continue
        source = Path(entry["path"])
        if not source.exists():
            missing.append(str(source))
            continue
        subprocess.run([
            subsetter, str(source), "--unicodes=U+0020-007E", "--flavor=woff2",
            "--layout-features=*", f"--output-file={output}",
        ], check=True)
    if missing:
        print("Skipped missing local sources:")
        print("\n".join(missing))


def google_css_url(entry):
    family = quote_plus(entry["family"])
    if entry.get("italic"):
        family += f":ital,wght@1,{entry['weight']}"
    else:
        family += f":wght@{entry['weight']}"
    return f"https://fonts.googleapis.com/css2?family={family}"


def ensure_font(entry):
    FONT_CACHE.mkdir(parents=True, exist_ok=True)
    matches = list(FONT_CACHE.glob(f"{entry['id']}.*"))
    if matches:
        return matches[0]

    with FONT_LOCK:
        matches = list(FONT_CACHE.glob(f"{entry['id']}.*"))
        if matches:
            return matches[0]
        if entry["source"] == "local":
            build_local_assets()
            output = FONT_CACHE / f"{entry['id']}.woff2"
            if not output.exists():
                raise FileNotFoundError(entry["path"])
            return output
        if entry["source"] == "custom":
            suffix = Path(urlparse(entry["url"]).path).suffix.lower()
            if suffix not in (".ttf", ".otf", ".woff", ".woff2"):
                suffix = ".font"
            output = FONT_CACHE / f"{entry['id']}{suffix}"
            run_curl(entry["url"], output)
            if output.stat().st_size > 12 * 1024 * 1024:
                output.unlink(missing_ok=True)
                raise ValueError("font file is too large")
            return output

        css = run_curl(google_css_url(entry)).decode("utf-8", "replace")
        urls = re.findall(r"url\((https://[^)]+)\)", css)
        if not urls:
            raise ValueError("Google Fonts did not return a font file")
        source_url = urls[-1]
        suffix = Path(urlparse(source_url).path).suffix or ".ttf"
        output = FONT_CACHE / f"{entry['id']}{suffix}"
        run_curl(source_url, output)
        return output


def rasterize(entry, font_path):
    width, height, row_bytes = 12, 24, 2
    font = ImageFont.truetype(str(font_path), size=entry.get("size", 19))
    threshold = entry.get("threshold", 88)
    packed = bytearray()
    for code in range(32, 127):
        char = chr(code)
        image = Image.new("L", (width, height), 0)
        draw = ImageDraw.Draw(image)
        advance = font.getlength(char)
        x = (width - advance) / 2
        draw.text((x, 0), char, font=font, fill=255)
        pixels = image.load()
        for y in range(height):
            for byte in range(row_bytes):
                value = 0
                for bit in range(8):
                    px = byte * 8 + bit
                    if px < width and pixels[px, y] >= threshold:
                        value |= 1 << (7 - bit)
                packed.append(value)
    if len(packed) != GLYPH_BYTES:
        raise ValueError("unexpected glyph data size")
    return bytes(packed)


def prepare(entry):
    path = ensure_font(entry)
    glyphs = rasterize(entry, path)
    return {
        "font": public_entry(entry),
        "fontUrl": f"/font/{entry['id']}",
        "glyphs": base64.b64encode(glyphs).decode("ascii"),
    }, glyphs


def board_request(path, method="GET", data=None, content_type="application/json", headers=None):
    request_headers = {
        "Authorization": f"Basic {BOARD_AUTH}",
        "Content-Type": content_type,
    }
    if headers:
        request_headers.update(headers)
    request = Request(BOARD_URL + path, method=method, data=data, headers=request_headers)
    with urlopen(request, timeout=8) as response:
        body = response.read()
        return json.loads(body.decode("utf-8")) if body else {"ok": True}


class FontLabHandler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def log_message(self, format_string, *args):
        print(f"{self.client_address[0]} {format_string % args}")

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 1024 * 1024:
            raise ValueError("invalid request body")
        return json.loads(self.rfile.read(length))

    def do_GET(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/api/catalog":
                self.send_json({"fonts": [public_entry(item) for item in CATALOG.values()]})
                return
            if parsed.path == "/api/state":
                try:
                    self.send_json(board_request("/api/state"))
                except Exception as exc:
                    self.send_json({"online": False, "error": str(exc)}, 503)
                return
            if parsed.path == "/api/theme":
                try:
                    self.send_json(board_request("/api/theme"))
                except Exception as exc:
                    self.send_json({"error": str(exc)}, 503)
                return
            if parsed.path == "/api/prepare":
                font_id = parse_qs(parsed.query).get("id", [""])[0]
                entry = CATALOG.get(font_id)
                if not entry:
                    raise ValueError("unknown font")
                payload, _ = prepare(entry)
                self.send_json(payload)
                return
            if parsed.path.startswith("/font/"):
                font_id = parsed.path.removeprefix("/font/")
                entry = CATALOG.get(font_id)
                if not entry:
                    self.send_error(404)
                    return
                path = ensure_font(entry)
                body = path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "font/woff2")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "public, max-age=31536000, immutable")
                self.end_headers()
                self.wfile.write(body)
                return
        except Exception as exc:
            self.send_json({"error": str(exc)}, 400)
            return
        super().do_GET()

    def do_POST(self):
        try:
            data = self.read_json()
            if self.path == "/api/brightness":
                percent = max(0, min(100, int(data["percent"])))
                result = board_request("/api/brightness", "POST", json.dumps({"percent": percent}).encode())
                self.send_json(result)
                return
            if self.path == "/api/animate":
                variant = max(0, min(3, int(data.get("variant", 1))))
                result = board_request(
                    "/api/animate", "POST",
                    json.dumps({"variant": variant}, separators=(",", ":")).encode(),
                )
                self.send_json(result)
                return
            if self.path == "/api/command":
                command = str(data.get("command", "")).strip()
                if not command or len(command) > 120 or "\r" in command or "\n" in command:
                    raise ValueError("invalid command")
                result = board_request(
                    "/api/command", "POST", command.encode("utf-8"), "text/plain"
                )
                self.send_json(result)
                return
            if self.path == "/api/theme":
                role = int(data["role"])
                color = str(data["color"])
                if role < 0 or role >= 14 or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
                    raise ValueError("invalid theme color")
                result = board_request(
                    "/api/theme", "POST",
                    json.dumps({"role": role, "color": color}, separators=(",", ":")).encode(),
                )
                self.send_json(result)
                return
            if self.path == "/api/apply":
                entry = CATALOG.get(str(data.get("id", "")))
                if not entry:
                    raise ValueError("unknown font")
                _, glyphs = prepare(entry)
                name = f"{entry['family']} {entry['variant']}"[:48]
                result = board_request(
                    "/api/live-font", "POST", glyphs, "application/octet-stream",
                    {"X-Font-Name": name},
                )
                self.send_json({**result, "name": name})
                return
            if self.path == "/api/prepare-custom":
                url = str(data.get("url", "")).strip()
                name = str(data.get("name", "Custom Font")).strip()[:40] or "Custom Font"
                if urlparse(url).scheme != "https":
                    raise ValueError("font URL must use https")
                digest = hashlib.sha256(url.encode()).hexdigest()[:12]
                font_id = f"custom-{digest}"
                entry = {
                    "id": font_id, "family": name, "variant": "Custom", "source": "custom",
                    "url": url, "tags": ["custom"], "size": 19, "threshold": 88,
                }
                CATALOG[font_id] = entry
                payload, _ = prepare(entry)
                self.send_json(payload)
                return
            self.send_json({"error": "not found"}, 404)
        except Exception as exc:
            self.send_json({"error": str(exc)}, 400)


def main():
    parser = argparse.ArgumentParser(description="FluxTerm LAN font laboratory")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--build-local-assets", action="store_true")
    args = parser.parse_args()
    build_local_assets()
    if args.build_local_assets:
        return
    server = ThreadingHTTPServer((args.host, args.port), FontLabHandler)
    print(f"FluxTerm Font Lab: http://{args.host}:{args.port}")
    print(f"Board: {BOARD_URL}")
    server.serve_forever()


if __name__ == "__main__":
    main()
