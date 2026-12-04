# SPDX-License-Identifier: GPL-3.0-only
"""GTK response-curve editor and interactive controller schematic."""

from math import hypot, pi

import gi

gi.require_version("Gtk", "4.0")
gi.require_foreign("cairo")
from gi.repository import Gtk

from .controller_art import FRONT, HEIGHT, REAR, WIDTH, draw
from .profile import BUTTONS


def plot_color(widget, cr, role, fallback):
    found, color = widget.get_style_context().lookup_color(f"station_{role}")
    cr.set_source_rgb(*(color.red, color.green, color.blue) if found else fallback)


class CurveGraph(Gtk.DrawingArea):
    """A normalized, four-point response curve with fixed endpoint outputs."""

    def __init__(self, points, move):
        super().__init__(content_width=250, content_height=174, hexpand=True)
        self.points = points
        self.move_point = move
        self.drag = None
        self.set_draw_func(self.draw_graph)
        self.set_tooltip_text("Drag a handle to edit the curve. The fields below also support keyboard input.")
        gesture = Gtk.GestureDrag()
        gesture.connect("drag-begin", self.begin_drag)
        gesture.connect("drag-update", self.update_drag)
        gesture.connect("drag-end", self.end_drag)
        self.add_controller(gesture)
        pointer = Gtk.EventControllerMotion()
        pointer.connect("motion", self.motion)
        self.add_controller(pointer)

    def bounds(self, width, height):
        return 39, 22, max(1, width - 54), max(1, height - 58)

    def screen_points(self, width, height):
        x, y, w, h = self.bounds(width, height)
        return [(x + u*w, y + (1-v)*h) for u, v in self.points()]

    def handles(self, width, height):
        positions = self.screen_points(width, height)
        return [(x, y + (13 if index == 0 else -12 if index == 3 else 0))
                for index, (x, y) in enumerate(positions)]

    def hit(self, x, y):
        positions = self.handles(self.get_width(), self.get_height())
        distance, index = min((hypot(x-a, y-b), i) for i, (a, b) in enumerate(positions))
        return index if distance < 15 else None

    def motion(self, _controller, x, y):
        self.set_cursor_from_name("grab" if self.hit(x, y) is not None else "default")

    def begin_drag(self, gesture, x, y):
        index = self.hit(x, y)
        if index is None:
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return
        self.drag = index, self.points()[index]
        self.set_cursor_from_name("grabbing")

    def update_drag(self, _gesture, dx, dy):
        if self.drag is None:
            return
        index, (u, v) = self.drag
        _, _, width, height = self.bounds(self.get_width(), self.get_height())
        self.move_point(index, min(1, max(0, u + dx/width)), min(1, max(0, v - dy/height)))
        self.queue_draw()

    def end_drag(self, gesture, dx, dy):
        self.update_drag(gesture, dx, dy)
        self.drag = None
        self.set_cursor_from_name("default")
        self.queue_draw()

    def draw_graph(self, _widget, cr, width, height):
        x, y, w, h = self.bounds(width, height)
        plot_color(self, cr, "base", (.075, .101, .159))
        cr.rectangle(x, y, w, h)
        cr.fill()
        cr.set_line_width(1)
        plot_color(self, cr, "border", (.19, .25, .36))
        for fraction in (0, .25, .5, .75, 1):
            cr.move_to(x + w*fraction, y)
            cr.line_to(x + w*fraction, y+h)
            cr.move_to(x, y + h*fraction)
            cr.line_to(x+w, y + h*fraction)
        cr.stroke()
        plot_color(self, cr, "muted", (.36, .44, .57))
        cr.set_dash([4, 5])
        cr.move_to(x, y+h)
        cr.line_to(x+w, y)
        cr.stroke()
        cr.set_dash([])

        points = self.screen_points(width, height)
        cr.set_line_width(2.5)
        plot_color(self, cr, "accent", (.60, .78, 1))
        cr.move_to(x, y+h)
        for point in points:
            cr.line_to(*point)
        cr.line_to(x+w, y)
        cr.stroke()
        for index, ((px, py), (hx, hy)) in enumerate(zip(points, self.handles(width, height))):
            cr.set_line_width(1.2)
            plot_color(self, cr, "accent", (.60, .78, 1))
            cr.move_to(px, py)
            cr.line_to(hx, hy)
            cr.stroke()
            cr.arc(hx, hy, 5.5 if index in (0, 3) else 7, 0, 2*pi)
            cr.fill_preserve()
            plot_color(self, cr, "surface", (.11, .17, .28))
            cr.stroke()

        plot_color(self, cr, "muted", (.73, .79, .89))
        cr.set_font_size(10)
        cr.move_to(1, y+4)
        cr.show_text("100%")
        cr.move_to(17, y+h)
        cr.show_text("0%")
        cr.move_to(x+w/2-17, height-3)
        cr.show_text("Input")
        cr.move_to(1, 12)
        cr.show_text("Output")


class ControllerDiagram(Gtk.Overlay):
    """Controller housing with overlays for live inputs and button assignments."""

    INPUT_NAMES = {0: "D-pad Up", 1: "D-pad Right", 2: "D-pad Down", 3: "D-pad Left",
                   14: "L3", 15: "R3", "home": "Home"}
    OUTPUT_CAPTIONS = {key: position[0] for key, position in (FRONT | REAR).items() if key < 16}
    OUTPUT_CAPTIONS.update({32: "Mac", 254: "K/M"})

    def __init__(self, rear, select=None, height=315):
        super().__init__()
        self.rear = rear
        self.positions = REAR if rear else {**FRONT, "home": ("", 208, 55, 35, 31)}
        self.canvas = Gtk.DrawingArea(content_width=330, content_height=height, hexpand=True)
        self.canvas.set_draw_func(self.draw_controller)
        self.set_child(self.canvas)
        self.fixed = Gtk.Fixed()
        self.add_overlay(self.fixed)
        self.hotspots = {}
        for key, (caption, _, _, _, _) in self.positions.items():
            button = Gtk.Button(label=caption, width_request=36, height_request=27)
            button.add_css_class("hotspot")
            if key == "home":
                button.add_css_class("home")
            if key in (4, 5, 7, 8, 14, 15, "home"):
                button.add_css_class("round")
            if select is not None and key in BUTTONS:
                button.connect("clicked", lambda _, source=key: select(source))
            else:
                button.set_focusable(False)
                button.set_can_target(False)
                button.update_property([Gtk.AccessibleProperty.LABEL], [self.input_name(key)])
            self.fixed.put(button, 0, 0)
            self.hotspots[key] = button
        self.canvas.connect("resize", self.place_buttons)

    @staticmethod
    def transform(width, height):
        scale = min(width / WIDTH, height / HEIGHT)
        return (width - WIDTH*scale)/2, (height - HEIGHT*scale)/2, scale

    def place_buttons(self, _area, width, height):
        left, top, scale = self.transform(width, height)
        for key, (_, x, y, w, h) in self.positions.items():
            button = self.hotspots[key]
            button_width = max(19, round(w*scale))
            button_height = max(19, round(h*scale))
            button.set_size_request(button_width, button_height)
            self.fixed.move(button, left + x*scale - button_width/2, top + y*scale - button_height/2)

    @staticmethod
    def output_caption(target):
        return ControllerDiagram.OUTPUT_CAPTIONS.get(target, str(target))

    def highlight(self, source, describe, caption):
        for key, button in self.hotspots.items():
            if key not in BUTTONS:
                continue
            mapped = caption(key)
            text = self.positions[key][0] if mapped is None else mapped
            if button.get_label() != text:
                button.set_label(text)
            if mapped is not None and len(text) > 2:
                button.add_css_class("compact-label")
            else:
                button.remove_css_class("compact-label")
            description = f"{BUTTONS[key]} · {describe(key)}"
            button.set_tooltip_text(description)
            button.update_property([Gtk.AccessibleProperty.LABEL], [description])
            if key == source:
                button.add_css_class("selected")
            else:
                button.remove_css_class("selected")

    def input_name(self, key):
        return self.INPUT_NAMES.get(key, BUTTONS.get(key))

    def set_pressed(self, pressed):
        for key, button in self.hotspots.items():
            active = self.input_name(key) in pressed
            if active != button.has_css_class("pressed"):
                if active:
                    button.add_css_class("pressed")
                else:
                    button.remove_css_class("pressed")

    def draw_controller(self, _area, cr, width, height):
        left, top, scale = self.transform(width, height)
        cr.translate(left, top)
        cr.scale(scale, scale)
        draw(cr, self.rear)


def absolute_curve(widgets, limit, precision=0, rescale_window=False):
    """Bind a graph to start, two interior points, and end in firmware units."""
    start, x1, y1, x2, y2, end = widgets

    def points():
        return [(x/limit, y/limit) for x, y in (
            (start.get_value(), 0), (x1.get_value(), y1.get_value()),
            (x2.get_value(), y2.get_value()), (end.get_value(), limit)
        )]

    def move(index, u, v):
        value = round(u * limit, precision)
        if index == 0:
            limit_start = end.get_value() - (0.4 if rescale_window else 1)
            start.set_value(min(value, limit_start) if rescale_window else min(value, x1.get_value(), limit_start))
        elif index == 3:
            limit_end = start.get_value() + (0.4 if rescale_window else 1)
            end.set_value(max(value, limit_end) if rescale_window else max(value, x2.get_value(), limit_end))
        elif index == 1:
            x1.set_value(min(x2.get_value(), max(value, start.get_value())))
            y1.set_value(round(v * limit, precision))
        else:
            x2.set_value(min(end.get_value(), max(value, x1.get_value())))
            y2.set_value(round(v * limit, precision))

    return CurveGraph(points, move)


def stick_curve(widgets):
    """Map the stick's internal control points into its active travel window."""
    preset, center, x1, y1, x2, y2, edge, _shape = widgets

    def points():
        left = center.get_value() / 100
        right = 1 - edge.get_value() / 100
        return [(left, 0), (left + (right-left)*x1.get_value()/127, y1.get_value()/127),
                (left + (right-left)*x2.get_value()/127, y2.get_value()/127), (right, 1)]

    def move(index, u, v):
        left, right = center.get_value(), 100 - edge.get_value()
        if index == 0:
            center.set_value(min(right - 1, round(u * 100)))
        elif index == 3:
            edge.set_value(min(99 - left, round((1-u) * 100)))
        elif right > left:
            preset.set_selected(3)
            position = round((u*100-left)*127/(right-left))
            if index == 1:
                x1.set_value(max(0, min(position, x2.get_value())))
                y1.set_value(round(v*127))
            else:
                x2.set_value(min(127, max(position, x1.get_value())))
                y2.set_value(round(v*127))

    return CurveGraph(points, move)


class StickPosition(Gtk.DrawingArea):
    """Live thumbstick position in normalized evdev coordinates."""

    def __init__(self):
        super().__init__(content_width=155, content_height=104, hexpand=True)
        self.x = self.y = .5
        self.set_draw_func(self.draw_position)

    def set_position(self, x, y):
        if (self.x, self.y) != (x, y):
            self.x, self.y = x, y
            self.queue_draw()

    def draw_position(self, _widget, cr, width, height):
        cx, cy = width/2, height/2
        radius = min(width, height)/2 - 9
        cr.set_line_width(1)
        cr.arc(cx, cy, radius, 0, 2*pi)
        plot_color(self, cr, "base", (.075, .10, .16))
        cr.fill_preserve()
        plot_color(self, cr, "border", (.26, .34, .49))
        cr.stroke()
        cr.arc(cx, cy, radius/2, 0, 2*pi)
        cr.stroke()
        cr.move_to(cx-radius, cy)
        cr.line_to(cx+radius, cy)
        cr.move_to(cx, cy-radius)
        cr.line_to(cx, cy+radius)
        cr.stroke()
        plot_color(self, cr, "accent", (.58, .77, 1))
        cr.arc(cx + (2*self.x-1)*radius, cy + (2*self.y-1)*radius, 6, 0, 2*pi)
        cr.fill()


class InputDashboard(Gtk.Box):
    """Controller overlays and analog readouts for the live input test."""

    STICK_AXES = ("Left stick X", "Left stick Y", "Right stick X", "Right stick Y")
    TRIGGERS = ("Left trigger", "Right trigger")

    def __init__(self, digital_triggers=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.digital_triggers = digital_triggers
        self.sticks = []
        self.meters = {}

        views = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=1,
                            max_children_per_line=2, column_spacing=10, row_spacing=10, homogeneous=True)
        self.diagrams = [ControllerDiagram(False, height=195), ControllerDiagram(True, height=195)]
        for name, diagram in zip(("Front", "Rear"), self.diagrams):
            card = self.panel(name)
            card.append(diagram)
            views.append(card)
        self.append(views)

        analog = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=1,
            max_children_per_line=3, column_spacing=10, row_spacing=10, homogeneous=True
        )
        for name in ("Left stick", "Right stick"):
            card = self.panel(name)
            drawing = StickPosition()
            values = Gtk.Label(label="X +0%   Y +0%", xalign=.5)
            values.add_css_class("live-values")
            card.append(drawing)
            card.append(values)
            analog.append(card)
            self.sticks.append((drawing, values))

        triggers = self.panel("Trigger buttons" if digital_triggers else "Trigger travel")
        for name in self.TRIGGERS:
            meter = Gtk.LevelBar(min_value=0, max_value=1, hexpand=True)
            readout = Gtk.Label(label="Released" if digital_triggers else "0%", xalign=1)
            readout.add_css_class("live-values")
            heading = Gtk.Box(spacing=6)
            title = Gtk.Label(label=name, xalign=0, hexpand=True)
            heading.append(title)
            heading.append(readout)
            triggers.append(heading)
            triggers.append(meter)
            self.meters[name] = meter, readout
        analog.append(triggers)
        self.append(analog)

    @staticmethod
    def panel(title):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.set_size_request(155, -1)
        card.add_css_class("panel")
        heading = Gtk.Label(label=title, xalign=0)
        heading.add_css_class("section")
        card.append(heading)
        return card

    def set_input(self, state):
        pressed = state.pressed_buttons()
        for diagram in self.diagrams:
            diagram.set_pressed(pressed)
        for i, (graph, label) in enumerate(self.sticks):
            x_name, y_name = self.STICK_AXES[i*2:i*2+2]
            x, y = state.axes.get(x_name, .5), state.axes.get(y_name, .5)
            graph.set_position(x, y)
            label.set_label(f"X {round(200*x-100):+d}%   Y {round(200*y-100):+d}%")
        for name, (meter, caption) in self.meters.items():
            if self.digital_triggers:
                key = "LT" if name == "Left trigger" else "RT"
                value = int(key in pressed)
                caption.set_label("Pressed" if value else "Released")
            else:
                value = state.axes.get(name, 0)
                caption.set_label(f"{round(value*100)}%")
            meter.set_value(value)
