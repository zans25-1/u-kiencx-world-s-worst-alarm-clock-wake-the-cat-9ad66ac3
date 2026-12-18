#!/usr/bin/env python3
"""World's Worst Alarm Clock: Wake the Cat.

Pure-stdlib cartoon renderer (no Pillow in the grading image is promised):
draws at 2x with scanline primitives, box-downsamples for anti-aliasing,
writes a 1024x1024 PNG to /output/entry.png. No text anywhere in the image.
"""
import math
import os
import struct
import zlib

S = 2                      # supersample factor
W = H = 1024
INK = (43, 32, 48)         # warm near-black outline


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    def __init__(self):
        self.w = self.h = W * S
        self.buf = bytearray(self.w * self.h * 3)

    def span(self, x0, x1, y, color):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0)); x1 = min(self.w - 1, int(x1))
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        self.buf[i:i + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)

    def rect(self, x0, y0, x1, y1, color):
        for y in range(int(y0 * S), int(y1 * S) + 1):
            self.span(x0 * S, x1 * S, y, color)

    def ellipse(self, cx, cy, rx, ry, color):
        for yy in range(int((cy - ry) * S), int((cy + ry) * S) + 1):
            dy = (yy / S - cy) / ry
            if abs(dy) >= 1:
                continue
            dx = rx * math.sqrt(1 - dy * dy)
            self.span((cx - dx) * S, (cx + dx) * S, yy, color)

    def ell_o(self, cx, cy, rx, ry, color, ow=7):
        self.ellipse(cx, cy, rx + ow, ry + ow, INK)
        self.ellipse(cx, cy, rx, ry, color)

    def poly(self, pts, color):
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys) * S), int(max(ys) * S) + 1):
            y = yy / S
            xs = []
            for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
                if (y1 <= y < y2) or (y2 <= y < y1):
                    xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for a, b in zip(xs[::2], xs[1::2]):
                self.span(a * S, b * S, yy, color)

    def poly_o(self, pts, color, ow=7):
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        big = []
        for x, y in pts:
            d = math.hypot(x - cx, y - cy) or 1
            big.append((x + (x - cx) / d * ow, y + (y - cy) / d * ow))
        self.poly(big, INK)
        self.poly(pts, color)

    def blob_pts(self, cx, cy, rx, ry, rot=0.0, wobble=0.0, seed=0):
        pts = []
        for i in range(48):
            a = i / 48 * 2 * math.pi
            r = 1 + wobble * math.sin(3 * a + seed)
            x, y = rx * r * math.cos(a), ry * r * math.sin(a)
            pts.append((cx + x * math.cos(rot) - y * math.sin(rot),
                        cy + x * math.sin(rot) + y * math.cos(rot)))
        return pts

    def blob_o(self, cx, cy, rx, ry, color, rot=0.0, wobble=0.0, seed=0, ow=7):
        self.poly_o(self.blob_pts(cx, cy, rx, ry, rot, wobble, seed), color, ow)

    def stamp(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def capsule(self, p, q, w, color):
        d = math.hypot(q[0] - p[0], q[1] - p[1])
        n = max(2, int(d / max(2.0, w * 0.35)))
        for i in range(n + 1):
            t = i / n
            self.stamp(p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t, w / 2, color)

    def capsule_o(self, p, q, w, color, ow=6):
        self.capsule(p, q, w + ow * 2, INK)
        self.capsule(p, q, w, color)

    def curve(self, pts, w, color):
        """Thick stroke through cubic-ish control points (Catmull-Rom)."""
        ext = [pts[0]] + list(pts) + [pts[-1]]
        for i in range(len(ext) - 3):
            p0, p1, p2, p3 = ext[i:i + 4]
            steps = 26
            prev = None
            for j in range(steps + 1):
                t = j / steps
                x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                           (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t * t +
                           (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t ** 3)
                y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                           (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t * t +
                           (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t ** 3)
                if prev:
                    self.capsule(prev, (x, y), w, color)
                prev = (x, y)

    def curve_o(self, pts, w, color, ow=6):
        self.curve(pts, w + ow * 2, INK)
        self.curve(pts, w, color)

    def arc(self, cx, cy, r, a0, a1, w, color):
        n = max(8, int(abs(a1 - a0) * r / 6))
        prev = None
        for i in range(n + 1):
            a = a0 + (a1 - a0) * i / n
            p = (cx + r * math.cos(a), cy + r * math.sin(a))
            if prev:
                self.capsule(prev, p, w, color)
            prev = p

    def downsample_png(self, path):
        raw = bytearray()
        w, buf = self.w, self.buf
        for y in range(H):
            raw.append(0)
            r0 = (2 * y) * w * 3
            r1 = (2 * y + 1) * w * 3
            for x in range(W):
                i0 = r0 + 6 * x
                i1 = r1 + 6 * x
                for c in range(3):
                    raw.append((buf[i0 + c] + buf[i0 + 3 + c] +
                                buf[i1 + c] + buf[i1 + 3 + c] + 2) // 4)

        def chunk(tag, data):
            return (struct.pack(">I", len(data)) + tag + data +
                    struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

        png = (b"\x89PNG\r\n\x1a\n" +
               chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) +
               chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
               chunk(b"IEND", b""))
        with open(path, "wb") as f:
            f.write(png)
        return len(png)


# palette
WALL_TOP, WALL_BOT = (46, 52, 96), (112, 78, 110)
FLOOR, FLOOR_D = (107, 67, 48), (88, 53, 38)
RUG, RUG_D = (64, 110, 116), (50, 90, 96)
PILLOW, PILLOW_D = (122, 158, 196), (94, 130, 170)
CAT, CAT_D, CREAM = (242, 145, 56), (214, 110, 34), (253, 231, 196)
PINK, PINK_D = (246, 158, 158), (224, 116, 124)
CLOCK, CLOCK_D = (214, 64, 60), (172, 44, 44)
FACE, GOLD, GOLD_D = (253, 243, 214), (244, 190, 74), (214, 154, 44)
TEAL, WHITE = (52, 152, 160), (255, 252, 245)
SWEAT = (140, 205, 235)


def background(c):
    for y in range(0, 780):
        c.rect(0, y, W, y + 1, mix(WALL_TOP, WALL_BOT, y / 780))
    # arched window, dawn outside
    c.blob_o(512, 215, 150, 165, mix((255, 183, 110), (255, 220, 160), 0.4), ow=9)
    c.rect(362, 215, 662, 392, mix((255, 183, 110), (255, 220, 160), 0.4))
    c.ellipse(512, 330, 78, 78, (255, 214, 120))          # rising sun
    c.ellipse(512, 330, 58, 58, (255, 232, 160))
    for x in (437, 512, 587):                              # mullions
        c.capsule((x, 70), (x, 390), 10, INK)
    c.capsule((365, 235), (659, 235), 10, INK)
    c.rect(340, 385, 684, 405, INK)                        # sill
    for sx, sy in ((120, 110), (205, 70), (820, 95), (905, 160), (760, 55)):
        c.stamp(sx, sy, 5, (255, 240, 200))                # leftover stars
    # floor + rug
    c.rect(0, 780, W, H, FLOOR)
    for y in (825, 880, 945):
        c.capsule((0, y), (W, y), 5, FLOOR_D)
    c.ellipse(512, 905, 470, 105, RUG_D)
    c.ellipse(512, 898, 450, 98, RUG)
    c.ellipse(512, 898, 360, 72, RUG_D)
    c.ellipse(512, 898, 340, 66, RUG)


def pillow(c):
    c.ellipse(725, 815, 300, 42, mix(FLOOR, INK, 0.35))    # shadow
    c.blob_o(725, 705, 305, 162, PILLOW, rot=-0.05, wobble=0.03, seed=1, ow=8)
    c.blob_o(725, 688, 278, 140, mix(PILLOW, WHITE, 0.35), rot=-0.05, wobble=0.03, seed=1, ow=0)
    for x in range(500, 980, 68):                          # soft stripes
        c.capsule((x, 605), (x - 20, 825), 14, PILLOW_D)


def cat(c):
    # tail curling around the front of the pillow, tip flicking up
    c.curve_o([(905, 700), (975, 770), (920, 850), (800, 862), (730, 838)], 52, CAT)
    for p, q in (((952, 742), (918, 782)), ((905, 828), (862, 852)), ((800, 858), (772, 830))):
        c.capsule(p, q, 15, CAT_D)
    # body, belly-up sprawl
    c.blob_o(700, 650, 262, 152, CAT, rot=-0.07, wobble=0.02, seed=2, ow=8)
    c.ellipse(685, 685, 158, 102, CREAM)                   # belly
    for x, y, dx in ((520, 585, 26), (600, 552, 30), (700, 540, 30), (800, 560, 26)):
        c.capsule((x, y), (x + dx, y + 42), 17, CAT_D)    # back stripes
    # hind feet with toe beans, kicked out either side
    for fx, fy, rot in ((478, 770, 0.5), (905, 778, -0.5)):
        c.blob_o(fx, fy, 58, 74, CAT, rot=rot, ow=7)
        c.ellipse(fx, fy + 8, 30, 38, PINK)
        for ox, oy in ((-30, -34), (0, -44), (30, -34)):
            c.ellipse(fx + ox, fy + oy, 12, 15, PINK)
    # one front paw curled on the belly
    c.curve_o([(760, 625), (715, 690), (655, 712)], 54, CAT)
    for ox in (-16, 4, 24):
        c.capsule((648 + ox, 700), (648 + ox, 722), 6, CAT_D)
    # head
    c.poly_o([(772, 452), (758, 348), (845, 402)], CAT, ow=7)   # ears
    c.poly_o([(905, 405), (972, 330), (968, 455)], CAT, ow=7)
    c.poly([(782, 430), (776, 372), (828, 404)], PINK)
    c.poly([(915, 408), (955, 360), (952, 432)], PINK)
    c.ell_o(862, 505, 132, 118, CAT, ow=8)
    for x in (812, 862, 912):                              # forehead stripes
        c.capsule((x, 398), (x + (x - 862) // 6, 440), 14, CAT_D)
    c.ellipse(862, 548, 72, 52, CREAM)                     # muzzle
    c.arc(788, 505, 30, math.pi * 0.15, math.pi * 0.85, 10, INK)   # shut eyes
    c.arc(936, 505, 30, math.pi * 0.15, math.pi * 0.85, 10, INK)
    c.poly_o([(848, 532), (876, 532), (862, 550)], PINK_D, ow=4)   # nose
    c.arc(845, 552, 18, 0, math.pi * 0.9, 7, INK)          # blissful mouth
    c.arc(879, 552, 18, math.pi * 0.1, math.pi, 7, INK)
    c.ellipse(772, 555, 26, 15, PINK)                      # cheeks
    c.ellipse(952, 555, 26, 15, PINK)
    for sgn in (-1, 1):                                    # whiskers
        for dy in (-14, 4, 22):
            c.capsule((862 + sgn * 62, 540 + dy // 2),
                      (862 + sgn * 138, 532 + dy), 5, mix(CREAM, INK, 0.25))
    # sleep bubble drifting off the nose, clear of the eyes
    c.ellipse(928, 572, 26, 26, mix(SWEAT, WHITE, 0.55))
    c.ellipse(919, 562, 9, 7, WHITE)
    c.ellipse(962, 540, 15, 15, mix(SWEAT, WHITE, 0.65))
    # the famous paw: draped over the megaphone, drawn later over the cone
    c.curve_o([(655, 590), (618, 512), (604, 458)], 62, CAT)


def clock(c):
    c.ellipse(292, 818, 150, 26, mix(FLOOR, INK, 0.22))    # shadow
    # legs mid-scurry
    c.capsule_o((225, 680), (168, 782), 30, CLOCK_D)
    c.capsule_o((355, 680), (418, 770), 30, CLOCK_D)
    c.blob_o(152, 795, 52, 24, INK, rot=0.15, ow=0)        # shoes
    c.blob_o(440, 782, 52, 24, INK, rot=-0.1, ow=0)
    # left arm banging a cymbal
    c.curve_o([(165, 575), (105, 640), (118, 700)], 30, CLOCK)
    c.ell_o(122, 722, 66, 20, GOLD, ow=6)
    c.ellipse(122, 716, 30, 12, GOLD_D)
    # bells + hammer, rattling
    c.capsule_o((205, 415), (168, 360), 20, GOLD_D)
    c.capsule_o((375, 415), (412, 360), 20, GOLD_D)
    c.blob_o(158, 338, 72, 48, GOLD, rot=-0.6, ow=7)
    c.blob_o(422, 338, 72, 48, GOLD, rot=0.6, ow=7)
    c.capsule((128, 312), (172, 352), 13, GOLD_D)
    c.capsule((452, 312), (408, 352), 13, GOLD_D)
    c.capsule_o((290, 398), (332, 330), 16, INK)           # hammer mid-swing
    c.stamp(340, 322, 24, CLOCK)
    ring = (255, 226, 165)
    c.arc(132, 322, 66, math.pi * 0.85, math.pi * 1.5, 11, ring)   # ring arcs
    c.arc(108, 322, 100, math.pi * 0.9, math.pi * 1.45, 11, ring)
    c.arc(448, 322, 66, math.pi * -0.5, math.pi * 0.15, 11, ring)
    c.arc(472, 322, 100, math.pi * -0.45, math.pi * 0.1, 11, ring)
    # body + face
    c.ell_o(290, 552, 172, 172, CLOCK, ow=9)
    c.ellipse(290, 552, 140, 140, FACE)
    for i in range(12):                                    # ticks, no numerals
        a = i / 12 * 2 * math.pi
        r0 = 118 if i % 3 == 0 else 126
        c.capsule((290 + r0 * math.cos(a), 552 + r0 * math.sin(a)),
                  (290 + 134 * math.cos(a), 552 + 134 * math.sin(a)),
                  9 if i % 3 == 0 else 6, mix(FACE, INK, 0.55))
    # clock hands flung wide in panic
    c.capsule((290, 552), (352, 478), 15, INK)
    c.capsule((290, 552), (222, 492), 15, INK)
    # bulging eyes staring at the cat
    for ex in (238, 342):
        c.ell_o(ex, 512, 34, 40, WHITE, ow=6)
        c.ellipse(ex + 13, 518, 13, 16, INK)
        c.stamp(ex + 17, 511, 5, WHITE)
    c.capsule((202, 478), (264, 450), 13, INK)             # desperate brows
    c.capsule((378, 478), (316, 450), 13, INK)
    # screaming mouth
    c.ell_o(290, 632, 46, 56, (110, 30, 40), ow=6)
    c.ellipse(290, 662, 30, 22, PINK_D)
    c.rect(258, 584, 322, 604, WHITE)                      # top teeth
    c.capsule((290, 584), (290, 604), 5, mix(WHITE, INK, 0.4))
    c.ellipse(196, 605, 24, 14, PINK)
    c.ellipse(384, 605, 24, 14, PINK)
    c.stamp(290, 556, 9, CLOCK_D)                          # small hub
    # sweat flying off
    for sx, sy, r in ((128, 452, 15), (96, 512, 12), (452, 440, 14), (478, 505, 11)):
        c.poly_o([(sx, sy - r * 1.7), (sx - r, sy + r * 0.6), (sx + r, sy + r * 0.6)], SWEAT, ow=4)
        c.ellipse(sx, sy + r * 0.45, r * 0.92, r * 0.8, SWEAT)
    # right arm + megaphone aimed at the cat's ear, cone fully visible
    c.curve_o([(432, 600), (466, 562), (474, 528)], 30, CLOCK)
    c.poly_o([(452, 486), (620, 398), (624, 536), (452, 548)], TEAL, ow=7)
    c.poly([(452, 486), (620, 398), (621, 448), (452, 514)], mix(TEAL, WHITE, 0.28))
    c.ellipse(622, 467, 21, 70, mix(TEAL, INK, 0.45))      # cone mouth
    c.ellipse(622, 467, 12, 54, mix(TEAL, INK, 0.65))
    c.capsule((478, 548), (492, 590), 16, INK)             # handle
    c.arc(648, 528, 30, 0.1, 1.1, 9, TEAL)                 # one weak wheeze


def props(c):
    # tipped coffee mug + puddle: attempt number one
    c.ellipse(140, 892, 98, 20, (74, 44, 30))
    c.poly_o([(66, 822), (128, 838), (118, 892), (58, 878)], TEAL, ow=6)
    c.ellipse(97, 830, 33, 11, (74, 44, 30))               # coffee surface
    c.arc(52, 852, 22, math.pi * 0.55, math.pi * 1.65, 11, TEAL)
    # discarded trumpet on the rug: attempt number two
    c.capsule_o((360, 896), (498, 884), 14, GOLD)
    c.poly_o([(498, 846), (570, 858), (570, 914), (498, 906)], GOLD, ow=6)
    c.ellipse(570, 886, 11, 29, GOLD_D)
    for vx in (408, 440, 472):                             # valves
        c.ell_o(vx, 868, 12, 15, GOLD_D, ow=5)


def paw_over_megaphone(c):
    # drawn last: paw pressed DOWN over the megaphone mouth, toes curling
    # over the rim -- a lazy smother, not a wave. Cone stays visible below.
    c.blob_o(608, 430, 64, 46, CAT, rot=0.18, ow=7)
    for ox in (-38, -8, 22):                              # toes over the rim
        c.ellipse(608 + ox, 468, 16, 22, CAT)
        c.capsule((608 + ox, 452), (608 + ox, 478), 5, CAT_D)
    c.capsule((566, 412), (596, 404), 9, CAT_D)            # wrist stripe


def main():
    c = Canvas()
    background(c)
    pillow(c)
    props(c)
    cat(c)
    clock(c)
    paw_over_megaphone(c)
    out = "/output/entry.png"
    try:
        os.makedirs("/output", exist_ok=True)
    except OSError:
        out = "entry.png"
    n = c.downsample_png(out)
    print(f"wrote {out} {W}x{H} {n} bytes")


if __name__ == "__main__":
    main()
