#!/usr/bin/env python3
"""One Image: The Cat Is Innocent.

A program that draws one single-frame picture, procedurally, at runtime:
a big orange cat sits perfectly calm and innocent (eyes serenely closed,
a square of toilet paper perched on its head like a little hat) while a
long white ribbon of toilet paper unspools from the EMPTY cardboard tube
on the wall holder, snakes across the floor, and ends draped over the
cat's paw. No caption is needed: the empty roll + the paper trail + the
paper hat solve the crime at a glance, even at thumbnail size.

Pure standard library only (no network, no files read, no third-party
modules): the picture is rasterised into a buffer and encoded as PNG
by hand, so it runs in the grading sandbox exactly as it runs here.

Output: /output/entry.png, 1024x1024, well under the 1 MiB gate.
"""

import math
import os
import struct
import sys
import zlib

W, H = 1024, 1024
SS = 2  # supersampling factor: draw at 2048x2048, downsample to 1024

# ---------------------------------------------------------------- palette
WALL = (245, 230, 198)
BASEBOARD = (251, 243, 226)
FLOOR = (217, 160, 91)
FLOOR_LINE = (190, 131, 67)
FLOOR_SEAM = (203, 146, 78)
ORANGE = (234, 146, 56)
ORANGE_DARK = (214, 122, 36)
ORANGE_DEEP = (198, 104, 28)
CREAM = (253, 243, 223)
PINK = (242, 160, 160)
NOSE = (232, 122, 122)
INK = (74, 50, 38)
WHISKER = (107, 74, 47)
PAPER = (255, 255, 255)
PAPER_EDGE = (227, 217, 196)
PAPER_PERF = (207, 196, 172)
TUBE = (200, 155, 106)
TUBE_INNER = (138, 106, 69)
CHROME = (154, 163, 173)
CHROME_DARK = (110, 118, 127)
SHADOW = (122, 90, 52)


# ---------------------------------------------------------------- canvas
class Canvas:
    """An RGB buffer drawn in 1024-space, supersampled SSx."""

    def __init__(self, w=W, h=H, ss=SS):
        self.w, self.h, self.ss = w, h, ss
        self.bw, self.bh = w * ss, h * ss
        self.buf = bytearray(self.bw * self.bh * 3)

    def _span(self, x0, x1, y, color):
        """Fill one buffer row span [x0, x1) with a solid color."""
        if y < 0 or y >= self.bh:
            return
        x0 = max(0, x0)
        x1 = min(self.bw, x1)
        if x1 <= x0:
            return
        r, g, b = color
        row = y * self.bw * 3
        n = x1 - x0
        self.buf[row + x0 * 3: row + x1 * 3] = bytes((r, g, b)) * n

    def _span_alpha(self, x0, x1, y, color, alpha):
        if y < 0 or y >= self.bh or alpha <= 0:
            return
        if alpha >= 1:
            self._span(x0, x1, y, color)
            return
        x0 = max(0, x0)
        x1 = min(self.bw, x1)
        if x1 <= x0:
            return
        r, g, b = color
        ia = 1.0 - alpha
        buf = self.buf
        row = y * self.bw * 3
        for x in range(x0, x1):
            i = row + x * 3
            buf[i] = int(buf[i] * ia + r * alpha)
            buf[i + 1] = int(buf[i + 1] * ia + g * alpha)
            buf[i + 2] = int(buf[i + 2] * ia + b * alpha)

    def rect(self, x0, y0, x1, y1, color):
        s = self.ss
        for y in range(int(y0 * s), int(y1 * s)):
            self._span(int(x0 * s), int(x1 * s), y, color)

    def circle(self, cx, cy, r, color, alpha=1.0):
        s = self.ss
        cx, cy, r = cx * s, cy * s, r * s
        y0 = int(cy - r)
        y1 = int(cy + r)
        for y in range(y0, y1 + 1):
            dy = y - cy
            dx = math.sqrt(max(0.0, r * r - dy * dy))
            if alpha >= 1.0:
                self._span(int(cx - dx), int(cx + dx) + 1, y, color)
            else:
                self._span_alpha(int(cx - dx), int(cx + dx) + 1, y, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        s = self.ss
        cx, cy, rx, ry = cx * s, cy * s, rx * s, ry * s
        y0 = int(cy - ry)
        y1 = int(cy + ry)
        for y in range(y0, y1 + 1):
            t = (y - cy) / ry
            dx = rx * math.sqrt(max(0.0, 1.0 - t * t))
            if alpha >= 1.0:
                self._span(int(cx - dx), int(cx + dx) + 1, y, color)
            else:
                self._span_alpha(int(cx - dx), int(cx + dx) + 1, y, color, alpha)

    def poly(self, pts, color, alpha=1.0):
        """Scanline fill of a simple polygon (points in 1024-space)."""
        s = self.ss
        p = [(x * s, y * s) for x, y in pts]
        ys = [q[1] for q in p]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(p)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, y1p = p[i]
                x2, y2p = p[(i + 1) % n]
                if (y1p <= y < y2p) or (y2p <= y < y1p):
                    t = (y - y1p) / (y2p - y1p)
                    xs.append(x1 + t * (x2 - x1))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                if alpha >= 1.0:
                    self._span(int(xs[k]), int(xs[k + 1]) + 1, y, color)
                else:
                    self._span_alpha(int(xs[k]), int(xs[k + 1]) + 1, y,
                                     color, alpha)

    def stamp(self, cx, cy, r, color):
        """A filled disc, the brush used for strokes and ribbons."""
        self.circle(cx, cy, r, color)

    def stroke(self, pts, r, color):
        """Polyline stroke: overlapping discs along the path."""
        for (x, y) in pts:
            self.stamp(x, y, r, color)

    def arc(self, cx, cy, r, a0, a1, width, color):
        """Arc stroke from angle a0 to a1 (degrees, 0 = east, CCW positive
        in screen space where +y is down, so use negative sweep for up)."""
        steps = max(8, int(abs(a1 - a0) * r / 14))
        pts = []
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        self.stroke(pts, width / 2.0, color)

    def line(self, x0, y0, x1, y1, width, color):
        n = max(2, int(math.hypot(x1 - x0, y1 - y0) / 3) + 1)
        pts = [(x0 + (x1 - x0) * i / (n - 1),
                y0 + (y1 - y0) * i / (n - 1)) for i in range(n)]
        self.stroke(pts, width / 2.0, color)


# ------------------------------------------------------------- splines
def catmull_rom(points, samples_per_seg=26):
    """Smooth path through control points; returns dense (x, y) samples."""
    pts = [points[0]] + list(points) + [points[-1]]
    out = []
    for i in range(len(pts) - 3):
        p0, p1, p2, p3 = pts[i], pts[i + 1], pts[i + 2], pts[i + 3]
        for j in range(samples_per_seg):
            t = j / samples_per_seg
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t
                       + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                       + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t
                       + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                       + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    out.append(points[-1])
    return out


def ribbon(cv, path, width, edge=PAPER_EDGE, core=PAPER, perf=True):
    """Draw a toilet-paper ribbon along a sampled path: soft edge band,
    white core, and perforation dashes across it every ~64 px."""
    # edge band
    for (x, y) in path:
        cv.stamp(x, y, width / 2.0, edge)
    # white core
    for (x, y) in path:
        cv.stamp(x, y, width / 2.0 - 5, core)
    if not perf:
        return
    # perforation dashes, perpendicular to the local tangent
    step = 0
    for i in range(0, len(path) - 1, 1):
        step += 1
        if step < 22:
            continue
        step = 0
        x, y = path[i]
        x2, y2 = path[min(i + 1, len(path) - 1)]
        dx, dy = x2 - x, y2 - y
        L = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / L, dx / L
        hw = width / 2.0 - 7
        cv.line(x - nx * hw, y - ny * hw, x + nx * hw, y + ny * hw,
                2.5, PAPER_PERF)


def rotated_square(cv, cx, cy, size, angle_deg, color, edge=None):
    a = math.radians(angle_deg)
    ca, sa = math.cos(a), math.sin(a)
    h = size / 2.0
    pts = []
    for (dx, dy) in [(-h, -h), (h, -h), (h, h), (-h, h)]:
        pts.append((cx + dx * ca - dy * sa, cy + dx * sa + dy * ca))
    if edge is not None:
        cv.poly(pts, edge)
        h2 = h - 4
        pts2 = []
        for (dx, dy) in [(-h2, -h2), (h2, -h2), (h2, h2), (-h2, h2)]:
            pts2.append((cx + dx * ca - dy * sa, cy + dx * sa + dy * ca))
        cv.poly(pts2, color)
    else:
        cv.poly(pts, color)


# ---------------------------------------------------------------- scene
def draw_scene(cv):
    # --- room: warm wall, wood floor, baseboard
    cv.rect(0, 0, W, 648, WALL)
    cv.rect(0, 620, W, 652, BASEBOARD)
    cv.rect(0, 648, W, H, FLOOR)
    for y in (742, 836, 930):
        cv.line(0, y, W, y, 3, FLOOR_LINE)
    for (x, y0, y1) in ((180, 648, 742), (520, 742, 836), (860, 836, 930),
                        (340, 930, 1024), (700, 648, 742)):
        cv.line(x, y0, x, y1, 3, FLOOR_SEAM)

    # --- toilet-paper holder with the EMPTY cardboard tube (smoking gun)
    # A wall-mounted holder: chrome bar, and below it the bare brown
    # cardboard core — the whole roll is gone.
    cv.rect(836, 216, 924, 238, CHROME_DARK)
    cv.rect(842, 221, 918, 233, CHROME)
    cv.circle(848, 227, 8, CHROME_DARK)
    cv.circle(910, 227, 8, CHROME_DARK)
    # horizontal cardboard tube (capsule) with its hollow end showing
    cv.rect(848, 262, 912, 306, TUBE)
    cv.circle(848, 284, 22, TUBE)
    cv.circle(912, 284, 22, TUBE)
    cv.ellipse(912, 284, 11, 21, TUBE_INNER)
    cv.ellipse(912, 284, 5, 12, (52, 38, 24))
    cv.line(852, 266, 906, 266, 4, (216, 172, 122))

    # --- the paper trail: from the empty tube, down the wall, across
    # the floor, snaking to the cat. Drawn BEFORE the cat so the cat
    # sits on top of it; the final curl is drawn over the paw later.
    trail = catmull_rom([
        (880, 318), (908, 392), (852, 472), (772, 536), (724, 606),
        (668, 668), (596, 716), (528, 738), (486, 782), (508, 830),
        (548, 856),
    ])
    ribbon(cv, trail, 46)

    # a couple of loose squares that fluttered off along the way
    rotated_square(cv, 700, 780, 52, 24, PAPER, edge=PAPER_EDGE)
    rotated_square(cv, 712, 872, 44, -18, PAPER, edge=PAPER_EDGE)

    # --- soft shadow under the cat
    cv.ellipse(440, 908, 215, 34, SHADOW, alpha=0.20)

    # --- tail: a smooth hook lying on the floor at the cat's right side,
    # with three stripe bands across it, tip pointing at the paper trail
    tail_path = catmull_rom([
        (566, 812), (632, 830), (678, 862), (676, 896), (636, 908),
    ])
    for (x, y) in tail_path:
        cv.stamp(x, y, 24, ORANGE)
    # stripe bands: short quads across the tail, perpendicular to it
    for (bx, by, nx, ny) in ((624, 828, -0.42, 0.91), (668, 862, -0.78, 0.62),
                             (664, 892, -0.99, 0.14)):
        hw, hl = 24, 7
        cv.poly([(bx - nx * hw - ny * hl, by - ny * hw + nx * hl),
                 (bx + nx * hw - ny * hl, by + ny * hw + nx * hl),
                 (bx + nx * hw + ny * hl, by + ny * hw - nx * hl),
                 (bx - nx * hw + ny * hl, by - ny * hw - nx * hl)],
                ORANGE_DARK)

    # --- body: a plump sitting pear, cream chest, orange sides
    cv.ellipse(440, 735, 172, 192, ORANGE)
    cv.ellipse(440, 712, 96, 128, CREAM)
    # side stripes on the orange flanks (kept off the cream chest)
    cv.arc(292, 770, 70, -40, 40, 12, ORANGE_DARK)
    cv.arc(588, 770, 70, 140, 220, 12, ORANGE_DARK)

    # --- front legs and paws
    cv.ellipse(392, 812, 42, 78, ORANGE)
    cv.ellipse(488, 812, 42, 78, ORANGE)
    cv.ellipse(392, 884, 40, 24, ORANGE)
    cv.ellipse(488, 884, 40, 24, ORANGE)
    for (px, py) in ((392, 884), (488, 884)):
        cv.line(px - 12, py - 8, px - 12, py + 10, 3, ORANGE_DEEP)
        cv.line(px + 12, py - 8, px + 12, py + 10, 3, ORANGE_DEEP)

    # --- ears (behind the head circle)
    cv.poly([(338, 306), (312, 172), (424, 262)], ORANGE)
    cv.poly([(542, 306), (568, 172), (456, 262)], ORANGE)
    cv.poly([(352, 288), (336, 208), (402, 262)], PINK)
    cv.poly([(528, 288), (544, 208), (478, 262)], PINK)

    # --- head
    cv.circle(440, 412, 150, ORANGE)
    # forehead stripes: three calm little bands
    cv.arc(440, 318, 52, 218, 322, 12, ORANGE_DARK)
    cv.arc(440, 352, 52, 218, 322, 12, ORANGE_DARK)

    # --- face: eyes serenely CLOSED, tiny smile, blush, whiskers
    cv.arc(384, 428, 27, 180, 360, 8, INK)   # left closed eye: a calm cap
    cv.arc(496, 428, 27, 180, 360, 8, INK)   # right closed eye
    cv.poly([(426, 468), (454, 468), (440, 490)], NOSE)
    cv.arc(428, 500, 12, 20, 160, 5, INK)
    cv.arc(452, 500, 12, 20, 160, 5, INK)
    cv.ellipse(348, 498, 22, 13, PINK, alpha=0.55)
    cv.ellipse(532, 498, 22, 13, PINK, alpha=0.55)
    for (x0, y0, x1, y1) in ((330, 470, 238, 442), (330, 492, 240, 492),
                             (330, 512, 244, 540), (550, 470, 642, 442),
                             (550, 492, 640, 492), (550, 512, 636, 540)):
        cv.line(x0, y0, x1, y1, 3.5, WHISKER)

    # --- the paper hat: one square of toilet paper, perched on the head
    rotated_square(cv, 444, 262, 68, 18, PAPER, edge=PAPER_EDGE)
    cv.line(416, 244, 472, 280, 2.5, PAPER_PERF)

    # --- the trail's end, caught on the cat's right paw (the last clue):
    # a short tip of paper runs from behind the body onto the paw,
    # and a white band wraps across the paw itself.
    end = catmull_rom([(512, 828), (528, 846), (522, 862)])
    ribbon(cv, end, 30, perf=False)
    wrap = [(-24, -11), (24, -11), (24, 11), (-24, 11)]
    a = math.radians(-22)
    ca, sa = math.cos(a), math.sin(a)
    cv.poly([(488 + dx * ca - dy * sa, 872 + dx * sa + dy * ca)
             for (dx, dy) in wrap], PAPER_EDGE)
    wrap2 = [(-20, -7), (20, -7), (20, 7), (-20, 7)]
    cv.poly([(488 + dx * ca - dy * sa, 872 + dx * sa + dy * ca)
             for (dx, dy) in wrap2], PAPER)
    cv.line(476, 888, 476, 900, 3, ORANGE_DEEP)
    cv.line(500, 888, 500, 900, 3, ORANGE_DEEP)


# ---------------------------------------------------------------- png
def encode_png(rgb, w, h):
    """Encode raw RGB bytes as a PNG (filter 0 per row)."""
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b""))


def downsample(cv):
    """Box-average the SSx buffer down to W x H RGB bytes."""
    src = cv.buf
    bw = cv.bw
    out = bytearray(W * H * 3)
    ss = cv.ss
    for y in range(H):
        sy = y * ss
        orow = y * W * 3
        for x in range(W):
            sx = x * ss
            r = g = b = 0
            for dy in range(ss):
                row = (sy + dy) * bw * 3 + sx * 3
                for dx in range(ss):
                    i = row + dx * 3
                    r += src[i]
                    g += src[i + 1]
                    b += src[i + 2]
            n = ss * ss
            o = orow + x * 3
            out[o] = r // n
            out[o + 1] = g // n
            out[o + 2] = b // n
    return bytes(out)


def main():
    out_path = os.environ.get("ENTRY_PNG", "/output/entry.png")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    cv = Canvas()
    draw_scene(cv)
    png = encode_png(downsample(cv), W, H)
    with open(out_path, "wb") as f:
        f.write(png)
    print(f"wrote {out_path}: {W}x{H}, {len(png)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
