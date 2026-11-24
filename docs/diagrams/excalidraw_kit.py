"""Small helpers to write Excalidraw files in the style of KAI's diagrams (Helvetica, clean lines, rounded boxes; bold
marked in customData, as KAI's), and to draw the same elements as a PNG (SVG through headless Chrome) for a preview.
Used by make_diagrams.py."""
import html
import json
import random
import subprocess
from pathlib import Path

INK, GREY, BLUE, PURPLE, VIOLET, ORANGE, RED, GREEN = ("#1e1e1e", "#495057", "#1971c2", "#5f3dc4", "#9c36b5", "#e8590c",
                                                       "#e03131", "#2f9e44")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CHAR = 0.53   # Helvetica: average character width as a share of the font size (for wrapping and centring)


def width_of(text, size):
    return max(len(line) for line in text.split("\n")) * size * CHAR


def wrap(text, width, size):
    """Lines no wider than width (by the average character width)."""
    out = []
    for para in text.split("\n"):
        line = ""
        for word in para.split(" "):
            test = f"{line} {word}".strip()
            if line and width_of(test, size) > width:
                out.append(line)
                line = word
            else:
                line = test
        out.append(line)
    return out


class Drawing:
    def __init__(self):
        self.els = []
        self.rng = random.Random(7)

    def _base(self, kind, x, y, w, h, color, **kw):
        e = {"type": kind, "id": f"e{len(self.els)}", "x": round(x, 2), "y": round(y, 2), "width": round(w, 2),
             "height": round(h, 2), "angle": 0, "strokeColor": color, "backgroundColor": "transparent", "fillStyle": "solid",
             "strokeWidth": 2, "strokeStyle": "solid", "roughness": 0, "opacity": 100, "groupIds": [], "frameId": None,
             "roundness": None, "seed": self.rng.randrange(1, 2 ** 31), "version": 1,
             "versionNonce": self.rng.randrange(1, 2 ** 31), "isDeleted": False, "boundElements": None, "updated": 1,
             "link": None, "locked": False}
        e.update(kw)
        self.els.append(e)
        return e

    def rect(self, x, y, w, h, color=INK, dashed=False):
        return self._base("rectangle", x, y, w, h, color, roundness={"type": 3}, strokeStyle="dashed" if dashed else "solid")

    def diamond(self, x, y, w, h, color=ORANGE):
        return self._base("diamond", x, y, w, h, color, roundness={"type": 2})

    def ellipse(self, x, y, w, h, color=INK):
        return self._base("ellipse", x, y, w, h, color, roundness={"type": 2})

    def text(self, x, y, text, size=15, color=GREY, bold=False, align="left", width=None):
        """align centre: x is the centre."""
        w = width_of(text, size)
        if align == "center":
            x = x - w / 2
        h = len(text.split("\n")) * size * 1.25
        return self._base("text", x, y, w, h, color, text=text, originalText=text, fontSize=size, fontFamily=2,
                          textAlign=align, verticalAlign="top", containerId=None, lineHeight=1.25, autoResize=True,
                          customData={"bold": bold})

    def lines(self, x, y, width, items, size=15, gap=0):
        """items: (text, color, bold); wrapped to width; returns the y below them."""
        for text, color, bold in items:
            for line in wrap(text, width, size):
                self.text(x, y, line, size, color, bold)
                y += size * 1.25
            y += gap
        return y

    def arrow(self, points, color=INK, both=False, dashed=False):
        (x0, y0) = points[0]
        rel = [[round(px - x0, 2), round(py - y0, 2)] for px, py in points]
        xs, ys = [p[0] for p in rel], [p[1] for p in rel]
        return self._base("arrow", x0, y0, max(xs) - min(xs), max(ys) - min(ys), color, roundness={"type": 2},
                          strokeStyle="dashed" if dashed else "solid", points=rel, lastCommittedPoint=None,
                          startBinding=None, endBinding=None, startArrowhead="arrow" if both else None,
                          endArrowhead="arrow", elbowed=False)

    def box(self, x, y, w, title, count="", items=(), color=INK, dashed=False, title_color=INK, pad=16, title_size=19):
        """A table / step box: bold title (count on the right), then wrapped lines. Returns its height."""
        top = y
        y += pad - 4
        self.text(x + pad, y, title, title_size, title_color, True)
        if count:
            self.text(x + w - pad - width_of(count, 15), y + 3, count, 15, GREY)
        y += title_size * 1.25 + 8
        y = self.lines(x + pad, y, w - 2 * pad, items)
        h = y - top + pad - 4
        self.rect(x, top, w, h, color, dashed)
        return h

    def centred_box(self, cx, y, w, h, title, sub="", color=INK, title_size=18, sub_size=15, shape="rect"):
        """A step in a flow: centred title and sub-lines."""
        x = cx - w / 2
        {"rect": self.rect, "diamond": self.diamond, "ellipse": self.ellipse}[shape](x, y, w, h, color)
        sub_lines = wrap(sub, w - 30, sub_size) if sub else []
        block = title_size * 1.25 + len(sub_lines) * sub_size * 1.25 + (4 if sub_lines else 0)
        ty = y + (h - block) / 2
        self.text(cx, ty, title, title_size, INK, True, "center")
        ty += title_size * 1.25 + 4
        for line in sub_lines:
            self.text(cx, ty, line, sub_size, GREY, False, "center")
            ty += sub_size * 1.25
        return x, y, w, h

    def shift(self, dy):
        """Moves everything drawn so far down by dy (to make room above)."""
        for e in self.els:
            e["y"] = round(e["y"] + dy, 2)

    def frame_title(self, x, y, title, sub, color):
        """A part's name at the top-left inside its frame, with a grey line under it."""
        self.text(x, y, title, 17, color, True)
        if sub:
            self.text(x, y + 23, sub, 14, GREY)

    # ---- output
    def save(self, path):
        doc = {"type": "excalidraw", "version": 2, "source": "make_diagrams.py", "elements": self.els,
               "appState": {"viewBackgroundColor": "#ffffff", "gridSize": None}, "files": {}}
        Path(path).write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")

    def svg(self):
        shapes = [e for e in self.els if e["type"] != "arrow"]   # an arrow's width/height span its points, which can run up or left
        arrows = [e for e in self.els if e["type"] == "arrow"]
        xs = [e["x"] + e["width"] for e in shapes] + [e["x"] + max(p[0] for p in e["points"]) for e in arrows]
        ys = [e["y"] + e["height"] for e in shapes] + [e["y"] + max(p[1] for p in e["points"]) for e in arrows]
        W, H = int(max(xs) + 30), int(max(ys) + 30)
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
               '<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
               '<path d="M0,0 L10,5 L0,10" fill="none" stroke="context-stroke" stroke-width="1.6"/></marker></defs>',
               f'<rect width="{W}" height="{H}" fill="#ffffff"/>']
        for e in self.els:
            c, dash = e["strokeColor"], ' stroke-dasharray="10 8"' if e["strokeStyle"] == "dashed" else ""
            x, y, w, h = e["x"], e["y"], e["width"], e["height"]
            if e["type"] == "rectangle":
                r = min(32, 0.25 * min(w, h)) if w > 0 and h > 0 else 0
                r = min(r, 16)
                out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="none" stroke="{c}" stroke-width="2"{dash}/>')
            elif e["type"] == "diamond":
                out.append(f'<polygon points="{x + w / 2},{y} {x + w},{y + h / 2} {x + w / 2},{y + h} {x},{y + h / 2}" fill="none" stroke="{c}" stroke-width="2"/>')
            elif e["type"] == "ellipse":
                out.append(f'<ellipse cx="{x + w / 2}" cy="{y + h / 2}" rx="{w / 2}" ry="{h / 2}" fill="none" stroke="{c}" stroke-width="2"/>')
            elif e["type"] == "arrow":
                pts = " ".join(f"{x + px},{y + py}" for px, py in e["points"])
                start = ' marker-start="url(#ah)"' if e["startArrowhead"] else ""
                out.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="2"{dash}{start} marker-end="url(#ah)"/>')
            elif e["type"] == "text":
                weight = "bold" if e["customData"].get("bold") else "normal"
                anchor, tx = ("middle", x + w / 2) if e["textAlign"] == "center" else ("start", x)
                for i, line in enumerate(e["text"].split("\n")):
                    ty = y + (i + 0.82) * e["fontSize"] * 1.25 - e["fontSize"] * 0.18
                    out.append(f'<text x="{tx}" y="{ty}" font-family="Helvetica, Arial, sans-serif" font-size="{e["fontSize"]}" '
                               f'font-weight="{weight}" fill="{c}" text-anchor="{anchor}">{html.escape(line)}</text>')
        out.append("</svg>")
        return "\n".join(out), W, H

    def png(self, path, scale=1.5):
        svg, W, H = self.svg()
        page = Path(path).with_suffix(".preview.html")
        page.write_text(f'<!doctype html><html><body style="margin:0">{svg}</body></html>', encoding="utf-8")
        subprocess.run([CHROME, "--headless", "--disable-gpu", "--hide-scrollbars", f"--force-device-scale-factor={scale}",
                        f"--window-size={W},{H}", f"--screenshot={Path(path).resolve()}", page.resolve().as_uri()],
                       check=True, capture_output=True)
        page.unlink()
        from PIL import Image   # headless Chrome can make the shot taller than the window: crop to the drawing
        with Image.open(path) as im:
            im.crop((0, 0, int(W * scale), int(H * scale))).save(path)
