# SPDX-License-Identifier: GPL-3.0-only
"""Original artwork measured against Flydigi's FP4 manual, Appearance page."""

from math import pi

import cairo

WIDTH, HEIGHT = 420, 281
FRONT = {
    10: ("LB", 114, 26, 40, 22), 11: ("RB", 302, 26, 40, 22),
    14: ("L3", 112, 89, 45, 45), 15: ("R3", 255, 148, 45, 45),
    6: ("⧉", 178, 83, 22, 22), 9: ("≡", 238, 83, 22, 22),
    0: ("↑", 159, 126, 23, 23), 1: ("→", 179, 148, 23, 23),
    2: ("↓", 159, 170, 23, 23), 3: ("←", 139, 148, 23, 23),
    8: ("Y", 304, 63, 26, 26), 5: ("B", 329, 89, 26, 26),
    4: ("A", 304, 113, 26, 26), 7: ("X", 279, 88, 26, 26),
}
# The device is viewed from behind, so its physical right trigger is on the left.
REAR = {
    13: ("RT", 100, 32, 38, 24), 12: ("LT", 320, 32, 38, 24),
    18: ("M1", 123, 148, 36, 28), 19: ("M2", 298, 148, 36, 28),
}


def path(cr, start, *segments):
    cr.move_to(*start)
    for segment in segments:
        if len(segment) == 2:
            cr.line_to(*segment)
        else:
            cr.curve_to(*segment)
    cr.close_path()


def rounded(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w-r, y+r, r, -pi/2, 0)
    cr.arc(x + w-r, y+h-r, r, 0, pi/2)
    cr.arc(x+r, y+h-r, r, pi/2, pi)
    cr.arc(x+r, y+r, r, pi, 3*pi/2)
    cr.close_path()


def fill(cr, color, outline=None):
    rgb(cr, color)
    if outline:
        cr.fill_preserve()
        rgb(cr, outline)
        cr.stroke()
    else:
        cr.fill()


def rgb(cr, color):
    cr.set_source_rgb(*(int(color[i:i+2], 16)/255 for i in (0, 2, 4)))


def gradient(cr, y0, y1, top, bottom):
    face = cairo.LinearGradient(0, y0, 0, y1)
    for stop, color in ((0, top), (1, bottom)):
        face.add_color_stop_rgb(stop, *(int(color[i:i+2], 16)/255 for i in (0, 2, 4)))
    cr.set_source(face)


def circle(cr, x, y, radius, color, outline=None):
    cr.arc(x, y, radius, 0, 2*pi)
    fill(cr, color, outline)


def shell(cr, rear):
    if rear:
        path(cr, (67, 45), (86, 29, 134, 23, 165, 25), (273, 25),
             (309, 22, 346, 29, 354, 44), (370, 72, 403, 173, 407, 207),
             (413, 250, 397, 271, 367, 271), (340, 247, 315, 222, 301, 216),
             (278, 209, 145, 208, 122, 216), (105, 224, 80, 250, 54, 271),
             (25, 271, 10, 250, 14, 209), (15, 177, 54, 70, 67, 45))
    else:
        path(cr, (71, 44), (92, 29, 139, 23, 167, 24), (249, 24),
             (282, 23, 332, 31, 346, 45), (357, 66, 389, 154, 395, 195),
             (403, 231, 390, 262, 358, 263), (340, 247, 309, 217, 292, 211),
             (281, 205, 264, 207, 249, 207), (164, 207), (148, 207, 133, 205, 122, 211),
             (105, 217, 76, 248, 58, 263), (26, 263, 15, 239, 20, 198),
             (22, 164, 62, 65, 71, 44))
    gradient(cr, 22, 270, "f4f6fc", "abb7c9")
    cr.fill_preserve()
    rgb(cr, "818fa4")
    cr.stroke()


def shoulder(cr, x, mirrored=False):
    cr.save()
    cr.translate(x, 0)
    if mirrored:
        cr.scale(-1, 1)
    path(cr, (0, 42), (4, 25, 8, 15, 19, 13), (42, 6, 53, 9, 62, 18),
         (74, 25, 84, 25, 91, 25), (51, 29, 26, 31, 0, 42))
    fill(cr, "cbd4e2", "8c99af")
    cr.restore()


def stick(cr, x, y):
    circle(cr, x, y, 35, "c9d5e7", "63768b")
    circle(cr, x, y, 31.5, "0b2850")
    circle(cr, x, y, 29, "1a64b6", "409de0")
    circle(cr, x, y, 24, "5ca1df")
    circle(cr, x, y, 21.5, "aab8cb", "52677e")
    circle(cr, x, y-1, 18, "dce3ed", "9aaabe")
    for index in range(24):
        cr.save()
        cr.translate(x, y)
        cr.rotate(index*pi/12)
        cr.move_to(19, 0)
        cr.line_to(21, 0)
        cr.restore()
    rgb(cr, "7d8ca0")
    cr.stroke()
    cr.move_to(x, y-39)
    cr.line_to(x, y-42)
    cr.stroke()


def front_details(cr):
    # The shell seams run around the textured front grips.
    rgb(cr, "9cacc2")
    cr.move_to(133, 26)
    cr.curve_to(113, 35, 99, 32, 86, 44)
    cr.curve_to(73, 60, 62, 109, 49, 130)
    cr.curve_to(37, 146, 66, 159, 89, 187)
    cr.curve_to(116, 210, 108, 205, 48, 260)
    cr.move_to(282, 26)
    cr.curve_to(304, 35, 316, 32, 330, 45)
    cr.curve_to(343, 60, 355, 109, 367, 130)
    cr.curve_to(380, 146, 347, 161, 327, 187)
    cr.curve_to(300, 210, 307, 204, 367, 260)
    cr.stroke()
    stick(cr, 112, 89)
    stick(cr, 255, 148)
    circle(cr, 159, 148, 34, "c7d1e0", "a0adc1")
    rounded(cr, 148, 115, 22, 66, 10)
    fill(cr, "e9eef7")
    rounded(cr, 126, 137, 66, 22, 10)
    fill(cr, "e9eef7")
    for key in (4, 5, 7, 8):
        _, x, y, _, _ = FRONT[key]
        circle(cr, x+1, y+2, 13, "9eabbe")
        circle(cr, x, y, 12, "e6edf6", "9aa9bf")
    for x, tilt in ((178, pi/4), (238, -pi/4)):
        cr.save()
        cr.translate(x, 83)
        cr.rotate(tilt)
        rounded(cr, -13, -5, 26, 10, 5)
        fill(cr, "d8e2f0", "9aa9bf")
        cr.restore()
    path(cr, (192, 42), (209, 50), (224, 42), (209, 71), (208, 58))
    fill(cr, "354c65")
    path(cr, (199, 49), (206, 54), (209, 65), (213, 54), (219, 49), (209, 53))
    fill(cr, "eef3f9")
    for x in (186, 212):
        rounded(cr, x, 190, 20, 6, 3)
        fill(cr, "dce6f4", "93a1b6")
    for y, color in ((168, "5ca9f1"), (176, "8398b1")):
        rounded(cr, 204, y, 9, 3, 1.5)
        fill(cr, color)


def rear_details(cr):
    rounded(cr, 159, 72, 102, 47, 6)
    fill(cr, "c6d1e0", "9baac0")
    rgb(cr, "8593a9")
    cr.set_font_size(9)
    cr.move_to(186, 98)
    cr.show_text("DIREWOLF 4")
    for center in (143, 278):
        rounded(cr, center-5, 80, 10, 29, 5)
        fill(cr, "8392a8", "728399")
        rounded(cr, center-3, 85, 6, 16, 3)
        fill(cr, "e8edf7")
    for x, direction in ((123, 1), (298, -1)):
        cr.save()
        cr.translate(x, 148)
        cr.scale(direction, 1)
        path(cr, (-20, -4), (-19, -11, -10, -17, -4, -20), (4, -23, 17, -9, 19, -5),
             (20, 4, 20, 10, 15, 12), (-14, 20), (-19, 17, -20, 9, -20, -4))
        fill(cr, "d7e0ec", "828fa3")
        cr.restore()
    rounded(cr, 195, 141, 29, 16, 4)
    fill(cr, "8796aa", "65758c")
    rounded(cr, 203, 143, 9, 12, 3)
    fill(cr, "eaf0f7")
    for x in (204, 215):
        circle(cr, x, 178, 3, "a3afbe", "8793a5")
    for x in (54, 365):
        circle(cr, x, 249, 6, "a9b5c7", "94a2b6")


def draw(cr, rear):
    cr.set_line_width(1.15)
    if not rear:
        shoulder(cr, 77)
        shoulder(cr, 340, mirrored=True)
    shell(cr, rear)
    if rear:
        shoulder(cr, 73)
        shoulder(cr, 346, mirrored=True)
        rear_details(cr)
    else:
        front_details(cr)
