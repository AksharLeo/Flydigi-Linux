# SPDX-License-Identifier: GPL-3.0-only
"""Native desktop controls for onboard profiles and joystick diagnostics."""

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Event, Thread
from time import monotonic

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from flydigi_linux import APP_NAME

from . import firmware
from .gyro import run_xinput
from .input import InputState, Joystick, SwitchMotion, VibrationPreview, discover_bluetooth_pads
from .library import (
    BACKUP_LIMIT, backup_directory, backup_files, backup_is_pinned, backup_label, delete_backup,
    rename_backup, save_backup, set_backup_pinned, write_profile,
)
from .mouse import native_mice
from .themes import HEX_COLOR, THEMES, Theme, available_themes, load_theme, save_custom_theme, save_theme
from .update_ui import AppUpdates
from .profile import (
    Action, BUTTONS, FACTORY_PROFILE_MODELS, Macro, Profile, STICK_DIRECTIONS,
    rescale_trigger_window, sample_profile,
)
from .protocol import (
    Controller, PROFILE_SLOTS, REPORT_RATES, SLOTS, STANDBY_MINUTES, SWITCH_SLOTS, change_hardware_toggle,
    change_report_rate, change_standby, profile_slot_label, save_onboard,
)
from .usb import DeviceError, USB, discover
from .widgets import ControllerDiagram, InputDashboard, absolute_curve, stick_curve

CSS = """
.station { background: @station_base; color: @station_text; }
.station headerbar, .station .footer { background: @station_chrome; color: @station_text; }
.station .rail { background: @station_chrome; padding: 22px 15px; border-right: 1px solid @station_border; }
.station stackswitcher { background: transparent; }
.station .settings-sidebar,
.station .settings-sidebar scrolledwindow,
.station .settings-sidebar viewport,
.station .settings-sidebar list {
    background: @station_chrome; color: @station_muted;
    border: none; box-shadow: none;
}
.station .settings-sidebar row {
    min-height: 38px; border-radius: 0; padding: 2px 12px;
    background: @station_chrome; color: @station_muted; box-shadow: none;
}
.station .settings-sidebar row:hover { background: mix(@station_chrome, @station_accent, .17); color: @station_text; }
.station .settings-sidebar row:focus-visible { outline: 2px solid @station_accent; outline-offset: -2px; }
.station .settings-sidebar row:selected { background: @station_overlay; color: @station_accent; }
.station .settings-sidebar row:selected:hover { background: mix(@station_overlay, @station_accent, .20); }
.station .stage { padding: 22px 28px; }
.station .summary { background: @station_overlay; border: 1px solid @station_border; border-radius: 16px; padding: 24px; }
.station .panel { background: @station_surface; border: 1px solid @station_border; border-radius: 12px; padding: 14px; }
.station .strip { border-bottom: 1px solid @station_border; padding: 6px 0; }
.station .muted { color: @station_muted; }
.station .live-indicator { color: @station_success; font-weight: 750; }
.station .live-values { font-variant-numeric: tabular-nums; color: @station_muted; }
.station .battery levelbar block.filled { background-color: @station_success; border-color: @station_success; }
.station .battery.full label.battery-status { color: @station_success; }
.station .battery.low label.battery-status { color: @station_error; }
.station .battery.low levelbar block.filled { background-color: @station_error; border-color: @station_error; }
.station .battery button { min-height: 21px; min-width: 21px; padding: 0 3px; }
.station .eyebrow { color: @station_muted; font-size: 10px; font-weight: 750; letter-spacing: 1px; }
.station .headline { font-size: 29px; font-weight: 800; }
.station .section { font-size: 16px; font-weight: 750; }
.station button { background: @station_surface; color: @station_text; border-color: @station_border; }
.station button:hover { background: mix(@station_surface, @station_accent, .20); border-color: @station_accent; }
.station button:active, .station button:checked { background: @station_overlay; }
.station button:checked:hover { background: mix(@station_overlay, @station_accent, .20); }
.station button:focus-visible { outline: 2px solid @station_accent; outline-offset: -2px; }
.station button:disabled { background: @station_surface; color: alpha(@station_muted, .62); border-color: @station_border; }
.station button.destructive-action { color: @station_error; }
.station headerbar windowcontrols button { background-color: transparent; color: @station_muted;
  border-color: transparent; transition: none; }
.station headerbar windowcontrols button:hover { background-color: mix(@station_chrome, @station_accent, .24);
  color: @station_accent; border-color: @station_border; }
.station headerbar windowcontrols button.close:hover { background-color: mix(@station_chrome, @station_error, .24);
  color: @station_error; }
.station headerbar windowcontrols button:active { background-color: @station_overlay; }
/* Keep the native controls and their layout, with glyphs independent of the desktop icon theme. */
.station headerbar windowcontrols button.minimize image,
.station headerbar windowcontrols button.maximize image,
.station headerbar windowcontrols button.close image { opacity: 0; min-width: 16px; min-height: 16px; }
.station headerbar windowcontrols button.minimize,
.station headerbar windowcontrols button.maximize,
.station headerbar windowcontrols button.close { background-repeat: no-repeat; background-position: center; }
.station headerbar windowcontrols button.minimize {
  background-image: linear-gradient(currentColor, currentColor); background-size: 12px 2px; }
.station headerbar windowcontrols button.maximize {
  background-image: linear-gradient(currentColor, currentColor), linear-gradient(currentColor, currentColor),
                    linear-gradient(currentColor, currentColor), linear-gradient(currentColor, currentColor);
  background-size: 12px 2px, 12px 2px, 2px 12px, 2px 12px;
  background-position: center calc(50% - 5px), center calc(50% + 5px),
                       calc(50% - 5px) center, calc(50% + 5px) center; }
window.station.maximized headerbar windowcontrols button.maximize {
  background-image: linear-gradient(currentColor, currentColor), linear-gradient(currentColor, currentColor),
                    linear-gradient(currentColor, currentColor), linear-gradient(currentColor, currentColor),
                    linear-gradient(currentColor, currentColor), linear-gradient(currentColor, currentColor);
  background-size: 8px 2px, 8px 2px, 2px 8px, 2px 8px, 8px 2px, 2px 8px;
  background-position: calc(50% - 2px) calc(50% - 2px), calc(50% - 2px) calc(50% + 5px),
                       calc(50% - 5px) calc(50% + 2px), calc(50% + 2px) calc(50% + 2px),
                       calc(50% + 2px) calc(50% - 5px), calc(50% + 5px) calc(50% - 2px); }
.station headerbar windowcontrols button.close {
  background-image: linear-gradient(45deg, transparent 44%, currentColor 44%, currentColor 56%, transparent 56%),
                    linear-gradient(135deg, transparent 44%, currentColor 44%, currentColor 56%, transparent 56%);
  background-size: 10px 10px, 10px 10px; }
.station .accent { background: @station_accent; color: @station_on_accent; font-weight: 750; }
.station .accent:hover { background: shade(@station_accent, 1.08); }
.station .accent:disabled { background: @station_overlay; color: @station_muted; }
.station button.hotspot { padding: 0; min-width: 0; min-height: 0; border-radius: 7px;
  background: transparent; color: #192f49; border: 1px solid transparent;
  box-shadow: none; text-shadow: none; font-weight: 750; }
.station button.hotspot.round { border-radius: 40px; }
.station button.hotspot.compact-label { font-size: 9px; }
.station button.hotspot:hover, .station button.hotspot:focus-visible { background: shade(@station_accent, 1.06);
  border-color: @station_on_accent; color: @station_on_accent; }
.station button.hotspot.selected { background: @station_accent; border-color: @station_on_accent; color: @station_on_accent; }
.station button.hotspot.selected:hover { background: shade(@station_accent, 1.06); }
.station button.hotspot.pressed { background: @station_success; border-color: @station_base; color: @station_base;
  transition: none; }
.station button.hotspot.home.pressed { background: alpha(@station_success, .48); border-color: @station_success; }
.station button.hotspot.pressed.selected { box-shadow: 0 0 0 2px @station_accent; border-color: @station_base; }
.station .badge { color: @station_muted; background: @station_overlay; border-radius: 12px; padding: 4px 10px; }
.station .unsaved { color: @station_warning; background: @station_overlay; }
.station .error-text { color: @station_error; }
.station .shortcut { padding: 7px 0; }
.station .shortcut + .shortcut { border-top: 1px solid @station_border; }
.station .shortcut-title { font-weight: 750; }
.station .keycap { min-width: 14px; color: @station_text; background: @station_overlay; font-weight: 750;
  border: 1px solid @station_border; border-bottom: 2px solid @station_border; border-radius: 6px; padding: 3px 8px; }
.station .keycap-timing { color: @station_muted; font-size: 11px; }
.station .footer { padding: 12px 22px; border-top: 1px solid @station_border; }
.station .theme-choice:checked { background: @station_overlay; border-color: @station_accent; }
.station .theme-choice:checked:hover { background: mix(@station_overlay, @station_accent, .20); }
.station button.link { color: @station_accent; }
"""
OUTPUTS = {255: "Default", **{key: BUTTONS[key] for key in range(16)}}
PAGES = ("Overview", "Buttons", "Sticks", "Triggers", "Gyro", "Vibration", "Macros", "Device", "Input test", "Guide", "Themes")
PAGE_DESCRIPTIONS = {
    "Overview": "See the connection and firmware, choose an onboard profile, and rename the loaded slot.",
    "Buttons": "Controls highlight as Linux receives input. Hover to see an assignment, or select a control to remap it or configure turbo.",
    "Sticks": "Change how far the sticks must move before they respond, their sensitivity across travel, and the output shape.",
    "Triggers": "Set where each pull starts registering and where it reaches full output. Open the response curve to tune the travel in between.",
    "Gyro": "Use controller motion to aim with the mouse or move a stick. Set the activation button and sensitivity here.",
    "Vibration": "Set the strength of each grip motor and test the motors individually.",
    "Macros": "Build timed sequences of button presses and stick movements, then assign them to a controller button.",
    "Device": "Controller-wide settings. Changes take effect when applied here.",
    "Input test": "Watch button presses and stick movement. The available tests depend on the connection mode.",
    "Guide": "Direwolf 4 reference for connection, gyro and maintenance.",
    "Themes": "Choose the colors used by Flydigi-Linux.",
}


def box(vertical=True, spacing=10, *classes):
    widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=spacing)
    for name in classes:
        widget.add_css_class(name)
    return widget


def label(text, *classes):
    widget = Gtk.Label(label=text, xalign=0, wrap=True)
    for name in classes:
        widget.add_css_class(name)
    return widget


def button(text, callback, accent=False):
    widget = Gtk.Button(label=text)
    widget.connect("clicked", callback)
    if accent:
        widget.add_css_class("accent")
    return widget


def choice(items, value):
    keys = list(items)
    widget = Gtk.DropDown.new_from_strings(list(items.values()))
    widget.set_selected(keys.index(value) if value in keys else Gtk.INVALID_LIST_POSITION)
    return widget, lambda: keys[widget.get_selected()] if widget.get_selected() < len(keys) else value


def number(value, maximum):
    widget = Gtk.SpinButton.new_with_range(0, max(maximum, value), 1)
    widget.set_value(value)
    return widget, widget.get_value_as_int


def row(text, *widgets):
    line = box(False, 8)
    title = label(text)
    title.set_hexpand(True)
    line.append(title)
    for widget in widgets:
        line.append(widget)
    return line


def shortcut(keys, timing, title, detail):
    entry = box(True, 4, "shortcut")
    combination = box(False, 4)
    for index, key in enumerate(keys):
        if index:
            combination.append(label("+", "muted"))
        cap = label(key, "keycap")
        cap.set_xalign(.5)
        combination.append(cap)
    if timing:
        combination.append(label(timing, "keycap-timing"))
    entry.append(combination)
    entry.append(label(title, "shortcut-title"))
    if detail:
        description = label(detail, "muted")
        description.set_max_width_chars(38)
        entry.append(description)
    return entry


class Station(Gtk.ApplicationWindow):
    def __init__(self, app, demo):
        super().__init__(application=app, title=APP_NAME, default_width=1100, default_height=770)
        self.add_css_class("station")
        self.styles = Gtk.CssProvider()
        # Keep palette rules inside .station, including when the desktop supplies GTK user CSS.
        Gtk.StyleContext.add_provider_for_display(self.get_display(), self.styles, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        self.themes = available_themes()
        self.theme = load_theme()
        self.apply_theme()
        self.connect("destroy", lambda window: Gtk.StyleContext.remove_provider_for_display(
            window.get_display(), window.styles))
        self.connect("close-request", self.close_requested)
        self.demo = demo
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.busy = False
        self.rendering = False
        self.rendered_page = None
        self.devices = []
        self.bluetooth_pads = []
        self.native_mouse = False
        self.mapping_source = 4
        self.show_button_input = None
        self.paddle_button = None
        self.stream_stop = None
        self.stream_kind = None
        self.stream_online = False
        self.auto_paddles = False
        self.monitor_requested = True
        self.after_paddles = None
        self.close_after_stream = False
        self.gyro_status = ""
        self.gyro_label = None
        self.profile = self.baseline = self.loaded = None
        self.identities = {}
        self.loaded_hardware = None
        self.form_errors = {}
        self.demo_active = 0
        self.settings = {}
        self.active = None
        self.active_device = None
        self.demo_profiles = [bytes(sample_profile().data) for _ in PROFILE_SLOTS]
        self.joystick = None
        self.motion_sensor = None
        self.raw_paddles = ()
        self.report_rate_result = {}
        self.stream_rate = None
        self.input_vibration_open = False
        self.vibration_preview = None
        self.vibration_pulse = None

        titlebar = Gtk.HeaderBar()
        window_title = label(APP_NAME, "section")
        window_title.set_wrap(False)
        titlebar.set_title_widget(window_title)
        self.files_menu = Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text="Profile files")
        files = Gio.Menu()
        files.append("Import profile…", "win.import")
        files.append("Export draft…", "win.export")
        files.append("Restore from backup…", "win.restore")
        self.files_menu.set_menu_model(files)
        titlebar.pack_end(self.files_menu)
        titlebar.pack_end(Gtk.Button(label="Manage backups", action_name="win.manage-backups"))
        self.app_updates = AppUpdates(self)
        titlebar.pack_end(self.app_updates.button)
        for name, callback in (("save", self.save), ("import", self.import_file), ("export", self.export),
                               ("restore", lambda *_: self.import_file(backups=True)),
                               ("manage-backups", self.manage_backups)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", callback)
            self.add_action(action)
        app.set_accels_for_action("win.save", ["<Primary>s"])
        self.set_titlebar(titlebar)
        root = box(True, 0)
        self.set_child(root)
        body = box(False, 0)
        body.set_vexpand(True)
        root.append(body)
        rail = box(True, 10, "rail")
        rail.set_size_request(215, -1)
        rail.set_hexpand(False)
        body.append(rail)
        rail.append(label("CONTROLLER", "eyebrow"))
        self.device_menu = Gtk.DropDown.new_from_strings([])
        controls = box(False, 6)
        self.device_menu.set_hexpand(True)
        controls.append(self.device_menu)
        refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Refresh devices")
        refresh.connect("clicked", self.refresh)
        controls.append(refresh)
        rail.append(controls)
        self.battery_panel = box(True, 4, "battery")
        self.battery_status = label("Battery · Not read", "muted")
        self.battery_status.add_css_class("battery-status")
        self.battery_bar = Gtk.LevelBar(min_value=0, max_value=5, mode=Gtk.LevelBarMode.DISCRETE)
        self.battery_refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Read battery level")
        self.battery_refresh.connect("clicked", self.read_battery)
        battery_line = box(False, 5)
        self.battery_status.set_hexpand(True)
        battery_line.append(self.battery_status)
        battery_line.append(self.battery_refresh)
        self.battery_panel.append(battery_line)
        self.battery_panel.append(self.battery_bar)
        self.polling_status = label("Polling rate · —", "muted")
        self.battery_panel.append(self.polling_status)
        rail.append(self.battery_panel)
        rail.append(label("ONBOARD SLOT", "eyebrow"))
        self.slot_menu = Gtk.DropDown.new_from_strings([profile_slot_label(slot) for slot in PROFILE_SLOTS])
        rail.append(self.slot_menu)
        self.load_button = button("Load selected slot", self.load)
        self.load_button.set_tooltip_text("Load the full profile into every editor.")
        self.activate_button = button("Make slot active", self.activate_slot)
        rail.append(self.load_button)
        rail.append(self.activate_button)
        rail.append(Gtk.Separator())
        self.device_selection = self.device_menu.connect("notify::selected", self.selection_changed)

        self.pages = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.pages.set_vexpand(True)
        self.sidebar = Gtk.StackSidebar(stack=self.pages)
        self.sidebar.add_css_class("settings-sidebar")
        self.sidebar.set_vexpand(True)
        self.sidebar.set_hexpand(False)
        rail.append(self.sidebar)
        panel = box(True, 0, "stage")
        panel.set_hexpand(True)
        panel.append(self.pages)
        body.append(panel)
        self.content = {}
        for name in PAGES:
            scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            page = box(True, 14)
            scroll.set_child(page)
            self.pages.add_titled(scroll, name, name)
            self.content[name] = page
        self.pages.connect("notify::visible-child-name", self.page_changed)

        footer = box(False, 12, "footer")
        root.append(footer)
        self.spinner = Gtk.Spinner()
        footer.append(self.spinner)
        status_box = box(True, 2)
        status_box.set_hexpand(True)
        self.selected_label = label("No profile loaded")
        self.status = label("Connect a Direwolf 4 in USB XInput mode.", "muted")
        status_box.append(self.selected_label)
        status_box.append(self.status)
        footer.append(status_box)
        self.dirty_badge = label("Unsaved changes", "badge", "unsaved")
        self.dirty_badge.set_valign(Gtk.Align.CENTER)
        footer.append(self.dirty_badge)
        self.discard_button = button("Revert draft", self.discard)
        self.factory_button = button("Restore defaults", self.restore_defaults)
        self.save_button = button("Save to controller", self.save, True)
        self.save_button.set_tooltip_text("Save the loaded profile (Ctrl+S)")
        for action in (self.discard_button, self.factory_button, self.save_button):
            action.set_valign(Gtk.Align.CENTER)
            footer.append(action)
        self.slot_menu.connect("notify::selected", lambda *_: self.update_controls())
        self.refresh()
        if self.demo:
            self.load()

    @property
    def dirty(self):
        return self.profile is not None and bytes(self.profile.data) != self.baseline

    @property
    def stream_running(self):
        return self.stream_kind is not None

    @property
    def device(self):
        index = self.device_menu.get_selected()
        return self.devices[index] if index < len(self.devices) else None

    @property
    def bluetooth_pad(self):
        index = self.device_menu.get_selected() - len(self.devices)
        return self.bluetooth_pads[index] if 0 <= index < len(self.bluetooth_pads) else None

    def refresh(self, *_, preferred=None, read_settings=True):
        if self.busy or self.stream_kind == "gyro":
            return
        if self.defer_paddle_operation(lambda: self.refresh(preferred=preferred, read_settings=read_settings)):
            return
        self.stop_input()
        selected = preferred if preferred is not None else self.device or self.bluetooth_pad
        self.devices = discover() if not self.demo else []
        self.bluetooth_pads = discover_bluetooth_pads() if not self.demo else []
        self.native_mouse = bool(native_mice()) if not self.demo else False
        if self.native_mouse and not (self.devices or self.bluetooth_pads):
            self.status.set_label("DirectInput mouse detected. Switch to XInput to load or save profiles.")
        names = [device.product + " · " + device.port for device in self.devices]
        names.extend(pad.connection_label for pad in self.bluetooth_pads)
        devices = self.devices + self.bluetooth_pads
        with self.device_menu.handler_block(self.device_selection):
            self.device_menu.set_model(Gtk.StringList.new(["Offline demo"] if self.demo else names))
            if selected in devices:
                self.device_menu.set_selected(devices.index(selected))
        if self.bluetooth_pad:
            self.status.set_label(f"Connected · {self.bluetooth_pad.connection_label}")
        if read_settings:
            self.settings.clear()
            self.report_rate_result.clear()
        self.render_page()
        if read_settings and self.device:
            self.read_settings(self.device)

    def update_controls(self):
        self.update_battery()
        if self.paddle_button is not None:
            self.update_paddle_button()
        self.polling_status.set_label(self.polling_rate_label())
        self.polling_status.set_visible(self.device is not None)
        gyro_mouse = self.stream_kind == "gyro"
        controls_ready = (self.demo or self.device is not None) and not self.busy and not gyro_mouse
        loaded = self.profile is not None and not self.busy
        self.pages.set_sensitive(not self.busy)
        self.sidebar.set_sensitive(not self.busy)
        self.device_menu.set_sensitive(not self.busy and not self.stream_running)
        self.slot_menu.set_sensitive(not self.busy and not gyro_mouse)
        self.load_button.set_sensitive(controls_ready)
        self.activate_button.set_sensitive(controls_ready and self.slot_menu.get_selected() in SLOTS)
        self.activate_button.set_tooltip_text("Use the controller's profile shortcut while in NS mode."
                                               if self.slot_menu.get_selected() in SWITCH_SLOTS else None)
        self.discard_button.set_sensitive(loaded and (self.dirty or bool(self.form_errors)))
        factory_supported = (loaded and self.loaded[1] in SLOTS and
                             (self.demo or self.loaded_hardware[0] in FACTORY_PROFILE_MODELS))
        self.factory_button.set_sensitive(loaded and bool(factory_supported))
        self.factory_button.set_tooltip_text(
            "Stage factory defaults for the entire loaded profile. Save to apply them on the controller."
            if not loaded or factory_supported else "Factory settings aren't available for this controller variant."
        )
        self.dirty_badge.set_visible(self.dirty)
        target_attached = self.demo or (self.loaded and any(item.port == self.loaded[0].port for item in self.devices))
        save_enabled = (loaded and self.dirty and not self.form_errors and bool(target_attached)
                        and not gyro_mouse)
        self.save_button.set_sensitive(save_enabled)
        self.lookup_action("save").set_enabled(save_enabled)
        for name in ("import", "export", "restore"):
            self.lookup_action(name).set_enabled(loaded)
        self.lookup_action("manage-backups").set_enabled(not self.busy)
        self.files_menu.set_sensitive(not self.busy)
        self.spinner.set_visible(self.busy)
        self.spinner.set_spinning(self.busy)
        if self.loaded:
            title = self.profile.title or "Untitled"
            source = f" · USB {self.loaded[0].port}" if self.loaded[0] and self.loaded[0] != self.device else ""
            self.selected_label.set_label(f"{title} · Editing {profile_slot_label(self.loaded[1])}{source}")
        else:
            self.selected_label.set_label("No profile loaded")

    def update_battery(self):
        identity = self.identities.get(self.device)
        self.battery_status.set_label(f"Battery · {identity.battery_label}" if identity else "Battery · Not read")
        classes = ["battery"]
        detail = "The controller reports coarse battery levels."
        level = identity.battery_level if identity else None
        if identity and identity.battery_full:
            level = 5
            classes.append("full")
            if identity.battery_likely_full:
                detail = "Full charge inferred from four bars with charging stopped over USB."
        elif identity and identity.battery_low:
            classes.append("low")
            detail = "The controller reports one bar or less. Its light flashes red at low power."
        self.battery_panel.set_css_classes(classes)
        self.battery_status.set_tooltip_text(detail)
        self.battery_bar.set_visible(level is not None)
        if level is not None:
            self.battery_bar.set_value(level)
        self.battery_refresh.set_sensitive(self.device is not None and not self.busy and self.stream_kind != "gyro")

    def read_battery(self, *_):
        device = self.device
        if not device:
            return

        def done(result):
            identity, _ = result
            self.identities[device] = identity
            self.status.set_label(f"Battery · {identity.battery_label}")

        def clear_reading():
            self.identities.pop(device, None)

        self.task("Reading battery…", lambda: self.on_controller(device, lambda _: None), done,
                  on_error=clear_reading)

    def selection_changed(self, *_):
        if not hasattr(self, "save_button"):
            return
        self.stop_input()
        self.render_page()
        if self.device:
            self.read_settings(self.device)
        elif self.bluetooth_pad:
            self.status.set_label(f"Connected · {self.bluetooth_pad.connection_label}")

    def defer_paddle_operation(self, proceed):
        if self.stream_kind != "paddles":
            return False
        self.after_paddles = proceed
        self.busy = True
        self.stop_stream()
        self.update_controls()
        return True

    def task(self, progress, work, done, *, on_error=None):
        if self.busy:
            return
        if self.stream_kind == "gyro":
            self.status.set_label("Stop gyro mouse before using this controller operation.")
            return
        if self.defer_paddle_operation(lambda: self.task(progress, work, done, on_error=on_error)):
            return
        self.stop_vibration()
        self.stop_input()
        self.busy = True
        self.status.set_label(progress)
        self.update_controls()
        future = self.executor.submit(work)

        def finish():
            self.busy = False
            try:
                done(future.result())
            except (DeviceError, OSError, ValueError) as error:
                if on_error is not None:
                    on_error()
                self.status.set_label(str(error))
            if not self.busy and not getattr(self, "closed", False):
                self.update_controls()
                self.render_page()
            return GLib.SOURCE_REMOVE

        future.add_done_callback(lambda _: GLib.idle_add(finish))

    def on_controller(self, device, work):
        with USB(device) as transport:
            controller = Controller(transport)
            identity = controller.identify()
            return identity, work(controller)

    def load(self, *_):
        slot, device = self.slot_menu.get_selected(), self.device
        def load_selected():
            resolved = self.loaded[0] if (device and self.loaded and self.loaded[0]
                                          and self.loaded[0].port == device.port and device not in self.devices) else device
            self.load_slot(resolved, slot)
        self.confirm_draft(f"Load {profile_slot_label(slot)}?", load_selected)

    def load_slot(self, device, slot):
        def work():
            if self.demo:
                return None, (self.demo_active, self.demo_profiles[slot], None)
            return self.on_controller(device, lambda c: (c.active_slot(), c.inspect_profile(slot), c.hardware_id))

        def done(result):
            identity, (active, data, hardware_id) = result
            new = Profile(data)
            self.active, self.active_device = active, device
            self.loaded = device, slot
            self.loaded_hardware = (identity.model, hardware_id) if identity else None
            self.profile, self.baseline = new, data
            self.form_errors.clear()
            if identity:
                self.identities[device] = identity
            self.status.set_label(f"Loaded {profile_slot_label(slot)}.")

        self.task(f"Loading {profile_slot_label(slot)}…", work, done)

    def save(self, *_, then=None):
        if not self.lookup_action("save").get_enabled():
            return
        device, slot = self.loaded
        before, after = self.baseline, bytes(self.profile.data)

        def progress(message):
            GLib.idle_add(self.status.set_label, message)

        def work():
            if self.demo:
                self.demo_profiles[slot] = after
                return device, after, None
            backup = None

            def keep_original(data):
                nonlocal backup
                if slot in SWITCH_SLOTS:
                    backup = save_backup(slot - SWITCH_SLOTS.start, data, switch=True)
                else:
                    backup = save_backup(slot, data)
                return backup

            candidate, saved = save_onboard(device, *self.loaded_hardware, slot, before, after, keep_original, progress)
            return candidate, saved, backup

        def done(result):
            candidate, self.baseline, backup = result
            self.loaded = candidate, slot
            self.profile = Profile(self.baseline)
            if device in self.identities and candidate != device:
                self.identities[candidate] = self.identities.pop(device)
            if self.active_device == device:
                self.active_device = candidate
            if candidate != device:
                if device in self.settings:
                    self.settings[candidate] = self.settings.pop(device)
                self.refresh(preferred=candidate, read_settings=False)
            name = profile_slot_label(slot)
            self.status.set_label(f"{name} saved and verified. Backup kept." if backup
                                  else f"{name} saved in this demo session.")
            if then:
                then()

        self.task(f"Saving {profile_slot_label(slot)}…", work, done)

    def activate_slot(self, *_):
        device, slot = self.device, self.slot_menu.get_selected()
        if slot not in SLOTS:
            return

        def done(_):
            if self.demo:
                self.demo_active = slot
            self.active, self.active_device = slot, device
            self.status.set_label(f"Slot {slot + 1} is active.")

        self.task("Switching profiles…", lambda: None if self.demo else self.on_controller(
            device, lambda c: c.select_slot(slot)
        ), done)

    def discard(self, *_):
        self.form_errors.clear()
        self.profile = Profile(self.baseline)
        self.status.set_label("Discarded local edits.")
        self.render_page()

    def restore_defaults(self, *_):
        if not self.factory_button.get_sensitive():
            return
        model = 132 if self.demo else self.loaded_hardware[0]
        slot = self.loaded[1] + 1

        def apply():
            profile = Profile(self.baseline)
            profile.restore_defaults(model)
            self.profile = profile
            self.form_errors.clear()
            message = (f"All profile defaults staged for slot {slot}. Save to apply them on the controller." if self.dirty
                       else f"Slot {slot} already uses the factory defaults.")
            self.status.set_label(message)
            self.render_page()

        self.confirm_draft(f"Restore all profile settings for slot {slot} to factory defaults?", apply,
                           discard_label="Restore defaults")

    def manage_backups(self, *_):
        window = Gtk.Window(
            title="Manage backups", transient_for=self, modal=True, default_width=540, default_height=380,
        )
        window.add_css_class("station")
        window.add_css_class("station")
        content = box(True, 12, "stage")
        window.set_child(content)
        content.append(label("Controller profile backups", "section"))
        content.append(label(
            f"Keep the newest {BACKUP_LIMIT} unpinned backups per slot. "
            "Pin any backup you want to keep. Unpinning an older backup may remove it.", "muted"
        ))
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        entries = box(True, 6)
        scroll.set_child(entries)
        content.append(scroll)
        status = label("", "muted")
        content.append(status)

        def refresh():
            while child := entries.get_first_child():
                entries.remove(child)
            try:
                backups = [(path, backup_is_pinned(path)) for path in backup_files()]
            except OSError as error:
                entries.append(label(f"Could not list backups. {error}", "error-text"))
                return
            if not backups:
                entries.append(label("No profile backups yet.", "muted"))
            for path, pinned in backups:
                name = backup_label(path) or path.stem
                action = "Unpin" if pinned else "Pin"
                pin = button(action, lambda _, backup=path, keep=not pinned: change_pin(backup, keep))
                pin.update_property([Gtk.AccessibleProperty.LABEL], [f"{action} backup {name}"])
                rename = button("Rename…", lambda _, backup=path: prompt_rename(backup))
                rename.update_property([Gtk.AccessibleProperty.LABEL], [f"Rename backup {name}"])
                delete = button("Delete…", lambda _, backup=path: confirm_delete(backup))
                delete.update_property([Gtk.AccessibleProperty.LABEL], [f"Delete backup {name}"])
                details = box(True, 2)
                details.set_hexpand(True)
                details.append(label(name))
                if backup_label(path):
                    details.append(label(path.stem.split("--", 1)[0], "muted"))
                line = box(False, 8, "strip")
                line.append(details)
                for control in (pin, rename, delete):
                    control.set_valign(Gtk.Align.CENTER)
                    line.append(control)
                entries.append(line)

        def prompt_rename(path):
            dialog = Gtk.Dialog(title="Rename backup", transient_for=window, modal=True)
            dialog.add_css_class("station")
            dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
            dialog.add_button("Rename", Gtk.ResponseType.ACCEPT).add_css_class("suggested-action")
            dialog.set_default_response(Gtk.ResponseType.ACCEPT)
            content = dialog.get_content_area()
            content.set_spacing(8)
            entry = Gtk.Entry(text=backup_label(path), placeholder_text="Backup name", activates_default=True)
            content.append(entry)
            content.append(label("Leave the name blank to restore the original filename.", "muted"))
            error_label = label("", "error-text")
            content.append(error_label)

            def response(dialog, result):
                if result == Gtk.ResponseType.ACCEPT:
                    try:
                        rename_backup(path, entry.get_text())
                    except (OSError, ValueError) as error:
                        error_label.set_label(str(error))
                        return
                    status.set_label("Backup renamed.")
                    refresh()
                dialog.destroy()

            dialog.connect("response", response)
            dialog.present()

        def change_pin(path, pinned):
            try:
                kept = set_backup_pinned(path, pinned)
            except FileNotFoundError:
                status.set_label("This backup has already been removed.")
            except (OSError, ValueError) as error:
                status.set_label(f"Could not update the backup. {error}")
            else:
                status.set_label("Backup pinned." if pinned else
                                 "Backup unpinned." if kept else
                                 "Backup unpinned and removed to keep the newest backups.")
            refresh()

        def confirm_delete(path):
            confirmation = Gtk.MessageDialog(
                transient_for=window, modal=True, text="Delete this backup permanently?", secondary_text=path.name,
            )
            confirmation.add_button("Cancel", Gtk.ResponseType.CANCEL)
            confirmation.add_button("Delete", Gtk.ResponseType.ACCEPT).add_css_class("destructive-action")
            confirmation.set_default_response(Gtk.ResponseType.CANCEL)

            def response(dialog, result):
                dialog.destroy()
                if result != Gtk.ResponseType.ACCEPT:
                    return
                try:
                    delete_backup(path)
                except FileNotFoundError:
                    status.set_label("This backup has already been removed.")
                except (OSError, ValueError) as error:
                    status.set_label(f"Could not delete the backup. {error}")
                else:
                    status.set_label(f"Deleted {path.name}.")
                refresh()

            confirmation.connect("response", response)
            confirmation.present()

        refresh()
        window.present()

    def choose_file(self, saving, handle, backups=False):
        action = Gtk.FileChooserAction.SAVE if saving else Gtk.FileChooserAction.OPEN
        dialog = Gtk.FileChooserNative.new(
            "Export onboard profile" if saving else "Import onboard profile", self, action,
            "Export" if saving else "Import", "Cancel"
        )
        if backups and backup_directory().is_dir():
            dialog.set_current_folder(Gio.File.new_for_path(str(backup_directory())))
        if saving:
            name = profile_slot_label(self.loaded[1]).lower().replace(" ", "-")
            dialog.set_current_name(f"direwolf-{name}.bin")

        def response(chooser, result):
            try:
                if result == Gtk.ResponseType.ACCEPT:
                    selected = chooser.get_file()
                    if selected is None or selected.get_path() is None:
                        raise ValueError("Choose a local file.")
                    handle(Path(selected.get_path()))
            except (OSError, DeviceError, ValueError) as error:
                self.status.set_label(str(error))
            finally:
                chooser.destroy()

        dialog.connect("response", response)
        dialog.show()

    def export(self, *_):
        data = bytes(self.profile.data)

        def write(path):
            write_profile(path, data)
            self.status.set_label(f"Exported {path.name}.")

        self.choose_file(True, write)

    def import_file(self, *_, backups=False):
        def read(path):
            profile = Profile(path.read_bytes())
            profile.data[225:227] = self.baseline[225:227]
            self.profile = profile
            self.form_errors.clear()
            self.status.set_label(f"{path.name} loaded as a draft for {profile_slot_label(self.loaded[1])}.")
            self.render_page()

        self.confirm_draft(
            "Replace the current draft?", lambda: self.choose_file(False, read, backups),
            discard_label="Continue without saving"
        )

    def confirm_draft(self, title, proceed, discard_label="Discard changes"):
        if not self.dirty and not self.form_errors:
            proceed()
            return
        dialog = Gtk.MessageDialog(
            transient_for=self, modal=True, text=title,
            secondary_text="You have edits that haven't been saved to the controller."
        )
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button(discard_label, Gtk.ResponseType.REJECT)
        if self.lookup_action("save").get_enabled():
            dialog.add_button("Save first", Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def response(window, result):
            window.destroy()
            if result == Gtk.ResponseType.ACCEPT:
                self.save(then=proceed)
            elif result == Gtk.ResponseType.REJECT:
                proceed()

        dialog.connect("response", response)
        dialog.present()

    def close_requested(self, *_):
        if self.busy:
            return True
        self.stop_vibration()
        if self.stream_running:
            self.close_after_stream = True
            self.stop_stream()
            return True
        if self.dirty or self.form_errors:
            def finish():
                self.profile = None
                self.form_errors.clear()
                self.close()
            self.confirm_draft(f"Close {APP_NAME}?", finish)
            return True
        self.closed = True
        self.stop_input()
        self.app_updates.close()
        self.executor.shutdown(wait=False)
        return False

    def page_changed(self, *_):
        self.gyro_label = None
        if self.stream_kind == "paddles" and not self.live_page():
            self.stop_stream()
        self.stop_input()
        if self.form_errors:
            self.form_errors.clear()
            self.status.set_label("Invalid values cleared. Your other draft edits are still available.")
        self.render_page()

    def render_page(self):
        name = self.pages.get_visible_child_name() if hasattr(self, "pages") else None
        if name not in self.content or self.rendering or self.form_errors:
            return
        self.rendering = True
        try:
            self.stop_vibration()
            self.stop_input()
            self.show_button_input = None
            self.paddle_button = None
            if self.rendered_page is not None:
                previous = self.content[self.rendered_page]
                while child := previous.get_first_child():
                    previous.remove(child)
            page = self.content[name]
            self.rendered_page = name
            if name != "Overview":
                titles = box(True, 4)
                if name != "Themes":
                    titles.append(label("PROFILE EDITOR" if name not in ("Device", "Input test", "Guide")
                                        else "CONTROLLER", "eyebrow"))
                titles.append(label(name, "headline"))
                titles.append(label(PAGE_DESCRIPTIONS[name], "muted"))
                page.append(titles)
            if name == "Overview":
                self.overview(page)
            elif name == "Input test":
                self.input_page(page)
            elif name == "Guide":
                self.guide_page(page)
            elif name == "Themes":
                self.themes_page(page)
            elif name == "Device":
                self.device_page(page)
            elif name == "Gyro":
                self.gyro_page(page)
            elif not self.profile:
                page.append(label("Load an onboard profile to edit these settings.", "muted"))
            elif name == "Buttons":
                self.buttons_page(page)
            elif name == "Sticks":
                self.sticks_page(page)
            elif name == "Triggers":
                self.triggers_page(page)
            elif name == "Vibration":
                self.vibration_page(page)
            elif name == "Macros":
                self.macros_page(page)
            self.update_controls()
            if self.live_page():
                GLib.idle_add(self.sync_live_input)
        finally:
            self.rendering = False

    def live_page(self):
        name = self.pages.get_visible_child_name()
        return (name == "Input test" and self.monitor_requested) or (name == "Buttons" and self.profile is not None)

    def sync_live_input(self):
        if self.busy or getattr(self, "closed", False) or not (self.device or self.bluetooth_pad) or not self.live_page():
            return
        if self.device and self.auto_paddles and not self.stream_running and not self.form_errors:
            self.start_stream("paddles")
        elif self.joystick is None and (not self.stream_running or self.stream_online and not self.stream_stop.is_set()):
            if self.pages.get_visible_child_name() == "Input test":
                self.start_input()
            elif self.show_button_input:
                self.open_input(self.show_button_input)

    def change(self, apply, message="Changes ready to save."):
        try:
            apply()
        except (DeviceError, ValueError) as error:
            self.status.set_label(str(error))
        else:
            self.status.set_label(message)
            self.update_controls()

    def bind_editor(self, controls, key, apply, feedback):
        profile = self.profile

        def edited(*_):
            if self.rendering or self.profile is not profile:
                return
            try:
                apply()
            except (DeviceError, ValueError) as error:
                self.form_errors[key] = str(error)
            else:
                self.form_errors.pop(key, None)
            feedback.set_label(self.form_errors.get(key, ""))
            feedback.set_visible(key in self.form_errors)
            self.status.set_label(
                "Fix the highlighted values before saving." if self.form_errors
                else ("Draft changes are ready to save." if self.dirty else "No unsaved changes.")
            )
            self.update_controls()

        handlers = []
        for widget in controls:
            signal = ("notify::selected" if isinstance(widget, Gtk.DropDown) else
                      "value-changed" if isinstance(widget, Gtk.SpinButton) else "changed")
            handlers.append(widget.connect(signal, edited))
        return handlers

    def overview(self, page):
        card = box(False, 22, "summary")
        info = box(True, 8)
        info.set_hexpand(True)
        info.append(label("CONTROLLER OVERVIEW", "eyebrow"))
        bluetooth = self.bluetooth_pad
        info.append(label(bluetooth.product if bluetooth else "Direwolf 4", "headline"))
        identity = self.identities.get(self.device)
        state = (
            "Offline demo" if self.demo else
            f"{identity.connection_label} · Firmware {identity.firmware}" if identity else
            "Connected over USB XInput" if self.device else
            f"{bluetooth.connection_label} · Open Input test. Connect through USB XInput to edit profiles."
            if bluetooth else
            "DirectInput · Native mouse interface detected" if self.native_mouse else
            "Connect with a USB cable or 2.4 GHz receiver"
        )
        info.append(label(state, "muted"))
        info.append(label(PAGE_DESCRIPTIONS["Overview"], "muted"))
        card.append(info)
        controller_icon = Gtk.Image.new_from_icon_name("input-gaming-symbolic")
        controller_icon.set_pixel_size(72)
        controller_icon.set_valign(Gtk.Align.CENTER)
        card.append(controller_icon)
        page.append(card)

        self.append_firmware_controls(page)

        settings = self.settings.get(self.device)
        quick_switch = settings.quick_switch if settings else None
        self.profile_tiles(page, SLOTS, quick_switch)
        if quick_switch is False:
            page.append(label("Enable Fast Swap Config in Device to switch slots from the controller.", "muted"))
        self.profile_tiles(page, SWITCH_SLOTS, quick_switch)
        page.append(label("Edit Switch slots over USB or the receiver. After saving, switch the controller to NS to use them.",
                          "muted"))
        if self.profile:
            profile = self.profile
            details = box(True, 10, "panel")
            details.append(label("Profile details", "section"))
            name = Gtk.Entry(text=profile.title, max_length=10)
            details.append(row("Name", name))
            feedback = label("", "error-text")
            feedback.set_visible(False)
            details.append(feedback)
            self.bind_editor([name], "profile-name", lambda: setattr(profile, "title", name.get_text()), feedback)
            page.append(details)
        else:
            page.append(label("Load a slot to edit its button assignments, response curves, and macros.", "muted"))

    def profile_tiles(self, page, bank, quick_switch):
        title = "PC profiles" if bank == SLOTS else "Switch profiles"
        page.append(row(title, self.active_slot_refresh()) if bank == SLOTS and self.device else label(title, "section"))
        tiles = box(False, 9)
        tiles.set_homogeneous(True)
        for index, slot in enumerate(bank):
            tile_content = box(True, 6)
            tile_content.append(label(f"Slot {index + 1}", "section"))
            if quick_switch:
                tile_content.append(label(f"Fn + {'ABXY'[index]}", "muted"))
            editing = self.loaded == (self.device, slot)
            active = self.active == slot and self.active_device == self.device
            tile_content.append(label(
                "Active · Editing" if active and editing else
                "Active" if active else "Editing" if editing else "Load profile", "muted"
            ))
            tile = Gtk.Button(child=tile_content)
            tile.add_css_class("panel")
            tile.set_sensitive(self.demo or self.device is not None)
            tile.connect("clicked", lambda _, index=slot: self.open_tile(index))
            tiles.append(tile)
        page.append(tiles)

    def append_firmware_controls(self, page, *, show_version=False):
        if self.demo:
            return
        if self.device:
            identity = self.identities.get(self.device)
            title = f"Controller firmware · {identity.firmware}" if show_version and identity else "Controller firmware"
            page.append(row(title, button("Check for firmware updates…", self.check_firmware)))
        for port in firmware.pending_ports():
            page.append(row(f"Firmware recovery · USB {port}", button(
                "Recover USB mode", lambda _, port=port: self.recover_firmware(port)
            )))

    def check_firmware(self, *_):
        device = self.device
        if not device:
            return

        def work():
            identity, _ = self.on_controller(device, lambda _: None)
            return identity, firmware.check_update(identity)

        def done(result):
            identity, offer = result
            self.identities[device] = identity
            if not offer:
                self.status.set_label(f"Flydigi offered no update for firmware {identity.firmware}.")
                return
            if not firmware.can_install(identity, offer):
                self.status.set_label(f"Flydigi offers {offer.version}. Linux installation is unverified for this transition.")
                return
            firmware.validate_connection(identity)
            if self.dirty or self.form_errors:
                self.status.set_label("Save or revert your profile edits before updating firmware.")
                return
            notes = f"\n\n{offer.notes}" if offer.notes else ""
            dialog = Gtk.MessageDialog(
                transient_for=self, modal=True, text=f"Update firmware to {offer.version}?",
                secondary_text=f"Installed version {identity.firmware}. All four profiles will be backed up.\n\n"
                f"{firmware.INSTALL_WARNING}{notes}",
            )
            dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
            dialog.add_button("Install update", Gtk.ResponseType.ACCEPT)
            dialog.set_default_response(Gtk.ResponseType.CANCEL)

            def response(window, choice):
                window.destroy()
                if choice == Gtk.ResponseType.ACCEPT:
                    self.run_firmware_operation(device.port, lambda: firmware.install(
                        device, identity, offer, lambda message: GLib.idle_add(self.status.set_label, message)
                    ))

            dialog.connect("response", response)
            dialog.present()

        self.task("Checking Flydigi for controller firmware…", work, done)

    def recover_firmware(self, port):
        self.run_firmware_operation(port, lambda: firmware.recover(port))

    def run_firmware_operation(self, port, operation):
        def work():
            try:
                return operation(), None
            except (DeviceError, OSError, ValueError) as error:
                return None, str(error)

        def done(result):
            recovered, error = result
            device, identity = recovered or (None, None)
            if device:
                self.identities[device] = identity
            self.settings = {device: settings for device, settings in self.settings.items() if device.port != port}
            self.report_rate_result.clear()
            self.refresh(preferred=device, read_settings=False)
            self.status.set_label(error or f"Controller responsive in XInput · firmware {identity.firmware}.")

        self.task("Preparing firmware operation…", work, done)

    def open_tile(self, slot):
        self.slot_menu.set_selected(slot)
        self.load()

    def active_slot_refresh(self):
        device = self.device

        def read(*_):
            def done(result):
                identity, slot = result
                self.identities[device] = identity
                self.active, self.active_device = slot, device
                self.status.set_label(f"Slot {slot + 1} is active.")

            self.task("Reading active slot…", lambda: self.on_controller(device, lambda c: c.active_slot()), done)

        refresh = button("Read active slot", read)
        refresh.set_sensitive(not self.stream_running)
        return refresh

    def buttons_page(self, page):
        columns = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=1,
            max_children_per_line=2, column_spacing=12, row_spacing=12
        )
        page.append(columns)
        diagram = box(True, 10, "panel")
        diagram.set_size_request(393, -1)
        diagram.append(label("Select a button", "section"))
        views = Gtk.Stack()
        editor = box(True, 10, "panel")
        editor.set_size_request(243, -1)
        source_menu, selected = choice(BUTTONS, self.mapping_source)
        assignment = box(True, 10)
        editor.append(row("Button assignment", source_menu))
        editor.append(assignment)
        button_indices = {key: index for index, key in enumerate(BUTTONS)}
        profile = self.profile

        def describe(key):
            target, mode, rate = profile.binding(key)
            if target == 32:
                return "Macro"
            output = BUTTONS[key] if target == 255 and key < 16 else OUTPUTS.get(
                target, "Keyboard / mouse" if target == 254 else f"Value {target}"
            )
            return f"{output} · Turbo {rate}/s" if mode in (1, 2) and rate else output

        def caption(key):
            target, _, _ = profile.binding(key)
            return None if target == 255 else ControllerDiagram.output_caption(target)

        def select(key):
            source_menu.set_selected(button_indices[key])

        front = ControllerDiagram(False, select)
        rear = ControllerDiagram(True, select)
        views.add_titled(front, "front", "Front")
        views.add_titled(rear, "rear", "Rear")
        diagram.append(Gtk.StackSwitcher(stack=views, halign=Gtk.Align.CENTER))
        diagram.append(views)
        diagram.append(self.paddle_detection_controls())
        columns.append(diagram)
        columns.append(editor)

        def show_assignment(*_):
            source = selected()
            if self.form_errors.pop("binding", None):
                self.status.set_label("Draft changes are ready to save." if self.dirty else "No unsaved changes.")
            self.mapping_source = source
            views.set_visible_child(rear if source in rear.hotspots else front)
            front.highlight(source, describe, caption)
            rear.highlight(source, describe, caption)
            child = assignment.get_first_child()
            while child:
                assignment.remove(child)
                child = assignment.get_first_child()
            target, mode, rate = profile.binding(source)
            if target == 32:
                assignment.append(row("Macro assigned", button("Open Macros", lambda _: self.pages.set_visible_child_name("Macros"))))
                self.update_controls()
                return

            choices = dict(OUTPUTS)
            if target not in choices:
                choices[target] = describe(source)
            output, target_value = choice(choices, target)
            turbo, mode_value = choice({0: "Off", 1: "Hold", 2: "Toggle"}, mode)
            frequency = Gtk.SpinButton.new_with_range(1, 30, 1)
            frequency.set_numeric(True)
            frequency.set_value(rate or 10)
            slider = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=frequency.get_adjustment(),
                               draw_value=False, hexpand=True)
            slider.set_round_digits(0)
            slider.update_property([Gtk.AccessibleProperty.LABEL], ["Turbo presses per second"])
            frequency.update_property([Gtk.AccessibleProperty.LABEL], ["Turbo presses per second"])
            rate_controls = box(False, 8)
            rate_controls.append(slider)
            rate_controls.append(frequency)
            rate_controls.set_sensitive(mode in (1, 2))
            assignment.append(row("Output", output))
            assignment.append(row("Turbo mode", turbo))
            assignment.append(label("Turbo presses per second"))
            assignment.append(rate_controls)
            feedback = label("", "error-text")
            feedback.set_visible(False)
            assignment.append(feedback)

            def apply():
                rate_controls.set_sensitive(mode_value() in (1, 2))
                profile.set_binding(source, target_value(), mode_value(), frequency.get_value_as_int())
                saved_target, _, _ = profile.binding(source)
                if saved_target != target_value():
                    with output.handler_block(output_handler):
                        output.set_selected(list(choices).index(saved_target))
                front.highlight(source, describe, caption)
                rear.highlight(source, describe, caption)

            output_handler, *_ = self.bind_editor([output, turbo, frequency], "binding", apply, feedback)
            self.update_controls()

        source_menu.connect("notify::selected", show_assignment)
        show_assignment()

        def show_input(state):
            pressed = state.pressed_buttons()
            front.set_pressed(pressed)
            rear.set_pressed(pressed)

        self.show_button_input = show_input

    def form(self, page, title, fields, apply, graph=None):
        card = box(True, 8, "panel")
        card.append(label(title, "section"))
        widgets = [widget for _, (widget, _) in fields]
        if graph:
            plot = graph(widgets)
            card.append(plot)
            for widget in widgets:
                signal = "notify::selected" if isinstance(widget, Gtk.DropDown) else "value-changed"
                widget.connect(signal, lambda *_: plot.queue_draw())
        for field, (widget, _) in fields:
            card.append(row(field, widget))
        feedback = label("", "error-text")
        feedback.set_visible(False)
        card.append(feedback)
        self.bind_editor(widgets, title, lambda: apply(*(getter() for _, (_, getter) in fields)), feedback)
        if isinstance(page, Gtk.FlowBox):
            card.set_size_request(270, -1)
        page.append(card)
        return card

    def response_cards(self, page):
        cards = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=2,
            min_children_per_line=1, homogeneous=True, column_spacing=12, row_spacing=12
        )
        page.append(cards)
        return cards

    def sticks_page(self, page):
        data = self.profile.data
        if self.loaded is not None:
            slot = self.loaded[1]
            use = ("Used in NS mode." if slot in SWITCH_SLOTS else
                   "Used over USB XInput, 2.4 GHz and Bluetooth Xbox. NS mode uses Switch slots.")
            page.append(label(f"{profile_slot_label(slot)} · {use}", "muted"))
        page.append(label("The controller may keep square corners in Bluetooth Xbox and Switch mode "
                          "even when Circular is saved.", "muted"))
        cards = self.response_cards(page)
        for side, title in enumerate(("Left stick", "Right stick")):
            start = 109 + side * 7
            extra = 790 + side * 12
            curve, center, x1, y1, x2, y2 = data[start:start + 6]
            curve_menu = choice({0: "Default", 1: "Instant", 2: "Delay", 3: "Custom"}, curve)
            fields = [
                ("Curve type", curve_menu),
                ("Inner dead zone (%)", number(center, 99)),
                ("First point X", number(x1, 127)), ("First point Y", number(y1, 127)),
                ("Second point X", number(x2, 127)), ("Second point Y", number(y2, 127)),
                ("Outer dead zone (%)", number(data[extra + 11], 99)),
                ("Output shape", choice({0: "Rectangle", 1: "Circular"}, data[extra + 10])),
            ]

            points = [fields[index][1][0] for index in range(2, 6)]
            updating = [False]

            def reset_points(*_, get_kind=curve_menu[1], controls=points, updating=updating):
                kind = get_kind()
                updating[0] = True
                try:
                    if kind in (0, 1, 2):
                        y = (64, 96, 32)[kind]
                        for control, value in zip(controls, (64, y, 127, 127)):
                            control.set_value(value)
                    for control in controls:
                        control.set_sensitive(kind == 3)
                finally:
                    updating[0] = False

            for control in points:
                control.set_sensitive(curve == 3)
            curve_menu[0].connect("notify::selected", reset_points)

            def apply(kind, dz, p1x, p1y, p2x, p2y, edge, shape, side=side, updating=updating):
                if not updating[0]:
                    self.profile.set_stick(side, kind, dz, p1x, p1y, p2x, p2y, edge, shape)

            self.form(cards, title, fields, apply, stick_curve)

    def triggers_page(self, page):
        cards = self.response_cards(page)
        self.trigger_card(cards, 123, "Left trigger")
        self.trigger_card(cards, 130, "Right trigger")
        page.append(label("Use the physical trigger switches to select linear or short-click travel.", "muted"))

    def trigger_card(self, cards, offset, title):
        card = box(True, 9, "panel")
        card.set_size_request(270, -1)
        card.append(label(title, "section"))
        data = self.profile.data
        region = slice(offset + 1, offset + 7)
        controls = []
        for value in data[region]:
            widget = Gtk.SpinButton.new_with_range(0, 100, 0.5)
            widget.set_digits(1)
            widget.set_value(value * 100/255)
            controls.append(widget)
        start, x1, y1, x2, y2, end = controls
        card.append(row("Dead zone (%)", start))
        card.append(row("Full output at (%)", end))
        advanced = Gtk.Expander(label="Advanced response curve")
        details = box(True, 7)
        details.append(label("Input is physical pull. Output is the pressure reported to the game.", "muted"))
        graph = absolute_curve(controls, 100, precision=1, rescale_window=True)
        details.append(graph)
        for name, widget in zip(("Point 1 input (%)", "Point 1 output (%)",
                                 "Point 2 input (%)", "Point 2 output (%)"), controls[1:5]):
            details.append(row(name, widget))
        advanced.set_child(details)
        card.append(advanced)
        feedback = label("", "error-text")
        feedback.set_visible(False)
        card.append(feedback)

        def wire(widget):
            return round(widget.get_value() * 255/100)

        def apply():
            values = [wire(widget) for widget in controls]
            if not values[0] <= values[1] <= values[3] <= values[5] or values[0] == values[5]:
                raise ValueError("Full output must come after the dead zone, and the curve points must stay in order.")
            data[region] = bytes(values)

        def resize_window(*_):
            left, right = wire(start), wire(end)
            if left >= right:
                return
            changed = rescale_trigger_window(data[region], left, right)
            x1.handler_block(x1_draft)
            x2.handler_block(x2_draft)
            try:
                x1.set_value(changed[1] * 100/255)
                x2.set_value(changed[3] * 100/255)
            finally:
                x1.handler_unblock(x1_draft)
                x2.handler_unblock(x2_draft)

        for widget in (start, end):
            widget.connect("value-changed", resize_window)
        handlers = self.bind_editor(controls, title, apply, feedback)
        x1_draft, x2_draft = handlers[1], handlers[3]
        for widget in controls:
            widget.connect("value-changed", lambda *_: graph.queue_draw())
        cards.append(card)

    def gyro_page(self, page):
        editing_switch = self.loaded is not None and self.loaded[1] in SWITCH_SLOTS
        mouse = box(True, 8, "panel")
        mouse.append(label("XInput gyro mouse", "section"))
        mouse.append(label("The Direwolf 4 has three rotation axes and three acceleration axes. "
                           "XInput mouse aiming uses yaw and pitch for horizontal and vertical movement.", "muted"))
        self.gyro_label = label(self.gyro_status or (
            "Switch to XInput with FN + D-pad Right to use the gamepad and gyro mouse together."
            if self.native_mouse else
            "Save Mouse in the active profile, then start gyro mouse before launching the game."
        ), "muted")
        mouse.append(self.gyro_label)
        start = button("Start gyro mouse", self.start_gyro, True)
        start.set_sensitive(self.device is not None and not self.stream_running)
        stop = button("Stop", lambda _: self.stop_stream())
        stop.set_sensitive(self.stream_kind == "gyro" and not self.stream_stop.is_set())
        mouse.append(row("", start, stop))
        if editing_switch:
            self.gyro_label = None
            page.append(label("These settings configure the Switch preset's onboard motion mapping. Use NS mode for native gyro.",
                              "muted"))
        else:
            page.append(mouse)
        if not self.profile:
            return
        data = self.profile.data
        keys = {255: "None", **BUTTONS}
        outputs = {0: "Off", 1: "Left stick", 2: "Right stick"}
        if not editing_switch or data[137] == 3:
            outputs[3] = "Mouse"
        fields = [
            ("Output", choice(outputs, data[137])),
            ("Activation button", choice(keys, data[138])),
            ("Activation mode", choice({0: "Toggle", 1: "Hold"}, data[139])),
            ("Dead zone", number(data[140], 127)), ("Horizontal sensitivity", number(data[141], 255)),
            ("Vertical sensitivity", number(data[142], 255)),
            ("Motion mode", choice({0: "Aim", 1: "Steering"}, data[143])),
            ("Second activation button", choice(keys, data[144])),
        ]
        mapping = self.form(page, "Motion mapping", fields,
                            lambda *values: data.__setitem__(slice(137, 145), bytes(values)))
        mapping.append(label(
            "On firmware 7.2.4.0 with Right stick output, M2 as the second activation button works only in Hold mode. "
            "In Toggle mode, use the primary activation button.", "muted"
        ))
        curve_labels = ("Start", "First point X", "First point Y", "Second point X", "Second point Y", "End")

        def apply_curve(start, x1, y1, x2, y2, end):
            if not start <= x1 <= x2 <= end:
                raise ValueError("Gyro curve input points must be in order.")
            data[830:836] = bytes((start, x1, y1, x2, y2, end))

        self.form(page, "Motion curve", [(name, number(value, 127))
                                        for name, value in zip(curve_labels, data[830:836])], apply_curve,
                  lambda widgets: absolute_curve(widgets, 127))

    def start_gyro(self, *_):
        self.start_stream("gyro")

    def paddle_detection_controls(self):
        control = self.paddle_button = button("Detect M1/M2", self.toggle_paddles)
        self.update_paddle_button()
        control.set_halign(Gtk.Align.START)
        explanation = label("The regular Linux driver reports the paddles’ mapped actions. "
                            "Individual detection switches to a virtual gamepad, briefly interrupting the connection.", "muted")
        explanation.set_max_width_chars(46)
        controls = box(True, 4)
        controls.append(control)
        controls.append(explanation)
        return controls

    def update_paddle_button(self):
        detecting = self.stream_kind == "paddles"
        self.paddle_button.set_label("Stop M1/M2 detection" if detecting else "Detect M1/M2")
        available = not self.stream_stop.is_set() if detecting else self.device is not None and not self.stream_running
        self.paddle_button.set_sensitive(available and not self.busy)
        self.paddle_button.set_tooltip_text(
            "M1 and M2 are already detected while gyro mouse is active." if self.stream_kind == "gyro" else None
        )

    def toggle_paddles(self, *_):
        if self.stream_kind == "paddles":
            self.auto_paddles = False
            self.stop_stream()
            self.update_paddle_button()
            return
        self.auto_paddles = True
        self.monitor_requested = True
        self.sync_live_input()

    def start_stream(self, kind):
        if not self.device or self.busy or self.stream_running:
            return
        if self.form_errors:
            self.status.set_label("Fix the highlighted values before starting raw input.")
            return
        device = self.device
        self.stream_stop = stop = Event()
        self.stream_kind = kind
        gyro_mouse = kind == "gyro"
        if gyro_mouse:
            self.gyro_status = "Opening the active profile and starting Linux gamepad and mouse output…"
            self.status.set_label("Starting gyro mouse…")
        self.update_controls()
        if self.show_button_input is not None:
            self.stop_input()
        else:
            self.render_page()

        def worker():
            error = None
            try:
                run_xinput(
                    device, stop,
                    lambda slot, key: GLib.idle_add(self.stream_ready, slot, key),
                    lambda rate, movement: GLib.idle_add(self.stream_stats, rate, movement),
                    lambda paddles: GLib.idle_add(self.stream_buttons, paddles),
                    gyro_mouse=gyro_mouse,
                )
            except DeviceError as failure:
                error = str(failure)
            except Exception as failure:
                logging.exception("Raw input session ended unexpectedly")
                error = f"Raw input session ended: {failure}"
            finally:
                GLib.idle_add(self.stream_finished, error)

        Thread(target=worker, name="direwolf-xinput", daemon=True).start()

    def stream_ready(self, slot, key):
        if self.stream_stop is None or self.stream_stop.is_set():
            return
        self.stream_online = True
        if self.stream_kind == "gyro":
            self.gyro_activation = key
            self.gyro_status = f"Running with slot {slot + 1}. {key}."
            self.status.set_label("Gyro mouse and gamepad are active.")
            if self.gyro_label:
                self.gyro_label.set_label(self.gyro_status)
        self.sync_live_input()

    def stream_buttons(self, paddles):
        self.raw_paddles = paddles
        if self.joystick:
            self.accept_input(self.paddle_events())

    def paddle_events(self):
        return [("button", BUTTONS[key], key in self.raw_paddles) for key in (18, 19)]

    def stream_stats(self, rate, movement):
        if self.stream_stop is not None and not self.stream_stop.is_set():
            self.stream_rate = rate
            if self.pages.get_visible_child_name() == "Input test":
                self.input_rate.set_label(f"Measured · {rate} reports/s")
            if self.stream_kind == "gyro":
                self.gyro_status = (f"{self.gyro_activation} · {rate} USB reports/s · "
                                    f"{movement} mouse updates/s")
                if self.gyro_label:
                    self.gyro_label.set_label(self.gyro_status)

    def stop_stream(self):
        if self.stream_stop is not None:
            self.stream_stop.set()
            message = "Stopping gyro mouse…" if self.stream_kind == "gyro" else "Stopping M1/M2 detection…"
            if self.stream_kind == "gyro":
                self.gyro_status = message
                if self.gyro_label:
                    self.gyro_label.set_label(message)
            self.status.set_label(message)

    def stream_finished(self, error):
        self.stop_vibration()
        self.stop_input()
        self.raw_paddles = ()
        self.stream_rate = None
        message = error or "Stopped. The controller is back on its regular Linux driver."
        if self.stream_kind == "gyro":
            self.gyro_status = message
        elif error:
            self.auto_paddles = False
        self.stream_kind = None
        self.stream_online = False
        self.stream_stop = None
        self.status.set_label(message)
        if self.close_after_stream:
            self.close_after_stream = False
            self.close()
            return
        if self.after_paddles:
            proceed, self.after_paddles = self.after_paddles, None
            self.busy = False
            proceed()
            return
        self.update_controls()
        if self.show_button_input is not None:
            self.sync_live_input()
        else:
            self.render_page()

    def vibration_page(self, page):
        self.vibration_controls(page)

    def vibration_controls(self, section, expander=None):
        if self.profile:
            data = self.profile.data
            self.form(section, "Grip motors", [
                ("Vibration", choice({0: "On", 255: "Off"}, data[145])),
                ("Left strength (%)", number(data[149], 100)),
                ("Right strength (%)", number(data[153], 100)),
            ], self.set_vibration)
        else:
            section.append(label("Load an onboard slot to edit its vibration settings.", "muted"))
        left = button("Left motor", lambda _: self.test_vibration(50, 0))
        right = button("Right motor", lambda _: self.test_vibration(0, 50))
        tests = row("Short vibration test", left, right)
        tests.set_sensitive(self.device is not None and not self.busy)
        section.append(tests)
        section.append(label("Continuous vibration test", "section"))
        toggles = tuple(Gtk.Switch(valign=Gtk.Align.CENTER) for _ in range(3))
        left_motor, right_motor, both_motors = toggles

        def set_toggle(index, active):
            toggle = toggles[index]
            with toggle.handler_block(handlers[index]):
                toggle.set_active(active)

        def reset():
            for index in range(len(toggles)):
                set_toggle(index, False)

        def changed(toggle, _):
            if toggle is both_motors:
                for index in (0, 1):
                    set_toggle(index, toggle.get_active())
            else:
                set_toggle(2, left_motor.get_active() and right_motor.get_active())
            self.update_vibration((left_motor, right_motor), reset, expander)

        handlers = [toggle.connect("notify::active", changed) for toggle in toggles]
        for name, toggle in zip(("Left motor", "Right motor", "Both motors"), toggles):
            toggle.set_sensitive(self.device is not None and not self.busy)
            toggle.update_property([Gtk.AccessibleProperty.LABEL], [f"Continuous vibration · {name}"])
            toggle.set_tooltip_text("Preview the draft motor strength while this switch is on.")
            section.append(row(name, toggle))

    def set_vibration(self, enabled, left, right):
        if left > 100 or right > 100:
            raise ValueError("Vibration strength must be from 0 to 100%.")
        data = self.profile.data
        data[145], data[149], data[153] = enabled, left, right

    def test_vibration(self, left, right):
        device = self.device or self.bluetooth_pad
        if not device or self.busy:
            return
        self.stop_vibration()
        try:
            self.vibration_pulse = pulse = VibrationPreview(device, virtual=self.stream_running)
            pulse.play(left, right, duration=250)
        except (DeviceError, OSError) as error:
            self.vibration_error(error)
            return

        def finish():
            if self.vibration_pulse is pulse:
                self.stop_vibration_pulse()
                self.status.set_label("Vibration test finished.")

        self.status.set_label("Testing vibration…")
        GLib.timeout_add(275, finish)

    def update_vibration(self, motors, reset, expander):
        if not any(motor.get_active() for motor in motors):
            if self.vibration_preview is not None:
                self.stop_vibration()
                self.status.set_label("Continuous vibration test stopped.")
            return
        if not self.device or self.busy:
            reset()
            return
        if self.vibration_preview is not None:
            self.refresh_vibration(self.vibration_preview)
            return
        self.stop_vibration_pulse()
        try:
            preview = VibrationPreview(self.device, virtual=self.stream_running)
        except (DeviceError, OSError) as error:
            reset()
            self.vibration_error(error)
            return
        self.vibration_preview = preview
        self.vibration_motors, self.reset_vibration_controls, self.vibration_expander = motors, reset, expander
        if self.refresh_vibration(preview):
            if expander:
                expander.set_label("Vibration · test running")
            self.status.set_label("Continuous vibration test running.")
            GLib.timeout_add(750, self.refresh_vibration, preview)

    def refresh_vibration(self, preview):
        if self.vibration_preview is not preview:
            return GLib.SOURCE_REMOVE
        strengths = (self.profile.data[149], self.profile.data[153]) if self.profile else (50, 50)
        try:
            preview.play(*(strength if motor.get_active() else 0
                           for motor, strength in zip(self.vibration_motors, strengths)))
        except OSError as error:
            self.vibration_error(error)
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def vibration_error(self, error):
        self.stop_vibration()
        self.status.set_label(f"Vibration test failed. {error}")

    def stop_vibration_pulse(self):
        if self.vibration_pulse is not None:
            pulse, self.vibration_pulse = self.vibration_pulse, None
            pulse.close()

    def stop_vibration(self):
        self.stop_vibration_pulse()
        if self.vibration_preview is None:
            return
        preview, self.vibration_preview = self.vibration_preview, None
        preview.close()
        self.reset_vibration_controls()
        if self.vibration_expander:
            self.vibration_expander.set_label("Vibration")
        self.vibration_motors = self.reset_vibration_controls = self.vibration_expander = None

    def macros_page(self, page):
        try:
            macros = {macro.button: macro for macro in self.profile.macros()}
        except DeviceError as error:
            page.append(label(str(error)))
            return
        candidates = {source: name for source, name in BUTTONS.items() if source not in macros}
        new_macro = button("New macro", lambda _: self.edit_macro(candidates=candidates), True)
        new_macro.set_sensitive(bool(candidates) and len(macros) < 5)
        page.append(row("Each profile holds up to five macros.", new_macro))
        for source, macro in macros.items():
            page.append(row(f"{BUTTONS.get(source, source)} · {len(macro.actions)} actions",
                            button("Edit", lambda _, macro=macro: self.edit_macro(macro))))

    def edit_macro(self, macro=None, *, candidates=None):
        title = f"Macro · {BUTTONS.get(macro.button, macro.button)}" if macro else "New macro"
        window = Gtk.Window(title=title, transient_for=self, modal=True,
                            default_width=550, default_height=450)
        body = box(True, 10, "stage")
        window.set_child(body)
        if macro is None:
            source_menu, selected_button = choice({None: "Choose a button", **candidates}, None)
            body.append(row("Controller button", source_menu))
        mode, mode_value = choice({1: "Play once", 2: "Repeat while held", 3: "Toggle repeat"}, macro.mode if macro else 1)
        interval, interval_value = number(macro.interval_ms if macro and macro.interval_ms is not None else 30, 2540)
        body.append(row("Playback", mode))
        body.append(row("Repeat interval (ms)", interval))
        body.append(label("Enter one action per line as time, action, and target. Use 10 ms steps."))
        body.append(label("Example: 0 press A\n100 release A\n200 left-stick Up\n300 left-stick Center", "muted"))
        editor = Gtk.TextView(monospace=True, vexpand=True)
        buffer = editor.get_buffer()
        event_names = {0: "release", 1: "press", 2: "left-stick", 3: "right-stick", 5: "hold"}
        if macro:
            lines = []
            for action in macro.actions:
                targets = STICK_DIRECTIONS if action.event in (2, 3) else BUTTONS
                lines.append(f"{action.at_ms} {event_names.get(action.event, action.event)} {targets.get(action.key, action.key)}")
            buffer.set_text("\n".join(lines))
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_child(editor)
        body.append(scroll)
        feedback = label("", "muted")
        body.append(feedback)

        def submit(_):
            source = macro.button if macro else selected_button()
            if source is None:
                return
            try:
                text = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)
                actions = []
                for line in text.splitlines():
                    if not line.strip():
                        continue
                    at, event, target = line.split(maxsplit=2)
                    kind = {name: key for key, name in event_names.items()}[event.lower()]
                    targets = STICK_DIRECTIONS if kind in (2, 3) else BUTTONS
                    key = {name.lower(): key for key, name in targets.items()}[target.strip().lower()]
                    actions.append(Action(int(at), key, kind))
                replacement = Macro(source, mode_value(), tuple(actions), interval_value())
                self.profile.replace_macro(source, replacement)
            except (KeyError, ValueError, DeviceError) as error:
                feedback.set_label(f"Check the sequence. {error}")
                return
            window.close()
            self.render_page()

        def remove(_):
            self.change(lambda: self.profile.replace_macro(macro.button, None))
            window.close()
            self.render_page()

        commit = button("Set in profile" if macro else "Add macro", submit, True)
        actions = [button("Cancel", lambda _: window.close()), commit]
        if macro:
            actions.insert(0, button("Remove macro", remove))
        else:
            commit.set_sensitive(False)
            source_menu.connect("notify::selected", lambda *_: commit.set_sensitive(selected_button() is not None))
        body.append(row("", *actions))
        window.present()

    def device_page(self, page):
        device = self.device
        self.append_firmware_controls(page, show_version=True)
        if not device:
            page.append(label("Connect a Direwolf 4 in USB XInput mode to edit device settings.", "muted"))
            return
        refresh = button("Refresh settings", lambda _: self.read_settings(device))
        refresh.set_sensitive(not self.stream_running)
        page.append(row("Controller-wide settings", refresh))
        connection = box(True, 8, "panel")
        connection.append(label("Connection", "section"))
        connection.append(label(self.polling_rate_label(), "muted"))
        page.append(connection)
        if device not in self.settings:
            return
        settings = self.settings[device]
        standby, polling = settings.standby_minutes, settings.report_rate
        rates = {value: f"{value} Hz" for value in sorted(REPORT_RATES.values())}
        if polling not in rates:
            rates[polling] = "Unknown"
        rate_widget, rate_selected = choice(rates, polling)
        set_rate = button("Set polling rate", lambda _: self.write_rate(device, rate_selected()))

        def update_rate_action(*_):
            set_rate.set_sensitive(not self.stream_running and rate_selected() is not None and rate_selected() != polling)

        rate_widget.connect("notify::selected", update_rate_action)
        update_rate_action()
        connection.append(row("New polling rate", rate_widget, set_rate))
        connection.append(label("Changing the polling rate briefly restarts the USB receiver.", "muted"))

        power = box(True, 8, "panel")
        power.append(label("Power", "section"))
        choices = {value: f"{value} min" for value in STANDBY_MINUTES}
        if standby not in choices:
            choices[standby] = f"Current value ({standby})"
        widget, selected = choice(choices, standby)
        power.append(row("Standby after", widget, button("Set", lambda _: self.write_sleep(device, selected()))))
        self.device_toggle(power, device, "dock_smart_sleep", "Dock Smart Sleep",
                           "Put the controller to sleep when you place it on a compatible charging dock.")
        page.append(power)

        shortcuts = box(True, 8, "panel")
        shortcuts.append(label("Shortcuts", "section"))
        self.device_toggle(shortcuts, device, "quick_switch", "Fast Swap Config",
                           "Use Fn + A, B, X, or Y to activate onboard slots 1, 2, 3, or 4. Works with the app closed.")
        self.device_toggle(shortcuts, device, "turbo_function", "Turbo Function",
                           "Enable the controller’s physical Turbo button shortcuts. Set per-button turbo in Buttons.")
        page.append(shortcuts)

        sticks = box(True, 8, "panel")
        sticks.append(label("Joystick processing", "section"))
        self.device_toggle(sticks, device, "rebounce", "Rebounce algorithm",
                           "Reduce unwanted input in the opposite direction when a stick snaps back to center.")
        self.device_toggle(sticks, device, "joystick_debounce", "Joystick debounce",
                           "Filter small, brief fluctuations in stick input.")
        debounce_on = settings.joystick_debounce is True
        self.device_toggle(
            sticks, device, "automatic_calibration", "Automatic calibration",
            "Adjust the stick centers when the controller has been still for about three seconds. "
            "Stick center compensation can prevent calibration."
            if debounce_on else "Turn on joystick debounce to use automatic calibration.",
            allow_change=debounce_on,
        )
        page.append(sticks)

    def device_toggle(self, page, device, field, title, description, *, allow_change=True):
        value = getattr(self.settings[device], field)
        toggle = Gtk.Switch(active=value is True, valign=Gtk.Align.CENTER)
        toggle.update_property([Gtk.AccessibleProperty.LABEL], [title])
        toggle.set_sensitive(allow_change and value is not None and not self.stream_running)
        toggle.connect("state-set", lambda _, enabled: self.write_device_toggle(device, field, title, enabled))
        page.append(row(title, toggle))
        page.append(label(description if value is not None else "The controller didn’t report this setting.", "muted"))

    def polling_rate_label(self):
        device = self.device
        if device not in self.settings:
            return "Polling rate · —"
        rate = self.settings[device].report_rate
        return f"Polling rate · {rate} Hz" if rate is not None else "Polling rate · Unknown"

    def read_settings(self, device):
        if self.busy or self.stream_kind == "gyro":
            return

        def done(result):
            identity, (settings, slot) = result
            self.identities[device] = identity
            self.settings[device] = settings
            self.active, self.active_device = slot, device
            self.status.set_label("Controller settings read.")

        self.task("Reading device settings…", lambda: self.on_controller(
            device, lambda c: (c.hardware_settings(), c.active_slot())
        ), done)

    def write_device_toggle(self, device, field, title, enabled):
        settings = self.settings[device]
        value = getattr(settings, field)
        if value is None or value == enabled:
            return True
        self.task(
            f"Updating {title}…",
            lambda: change_hardware_toggle(device, field, enabled),
            lambda candidate: self.setting_changed(
                device, candidate, replace(settings, **{field: enabled}),
                f"{title} verified · {'On' if enabled else 'Off'}."
            ),
        )
        return True

    def write_sleep(self, device, minutes):
        settings = self.settings[device]
        if minutes == settings.standby_minutes:
            return
        self.task(
            "Setting standby and checking the controller…",
            lambda: change_standby(device, minutes),
            lambda candidate: self.setting_changed(device, candidate, replace(settings, standby_minutes=minutes),
                                                   f"Standby verified · {minutes} min.")
        )

    def write_rate(self, device, hertz):
        settings = self.settings[device]
        if hertz is None or hertz == settings.report_rate:
            return
        self.settings.pop(device)
        self.report_rate_result.pop(device, None)

        def done(candidate):
            self.report_rate_result.pop(candidate, None)
            self.setting_changed(device, candidate, replace(settings, report_rate=hertz),
                                 f"Polling rate verified · {hertz} Hz.")

        self.task(
            "Changing polling rate and waiting for the receiver…",
            lambda: change_report_rate(device, hertz),
            done,
        )

    def setting_changed(self, previous, candidate, settings, message):
        self.settings.pop(previous, None)
        self.settings[candidate] = settings
        if self.loaded and self.loaded[0] == previous:
            self.loaded = candidate, self.loaded[1]
        if previous in self.identities and previous != candidate:
            self.identities[candidate] = self.identities.pop(previous)
        if self.active_device == previous:
            self.active_device = candidate
        if candidate != previous:
            self.refresh(preferred=candidate, read_settings=False)
        self.status.set_label(message)

    def test_rate(self, *_):
        device = self.device
        if not device:
            return

        def done(result):
            self.report_rate_result[device] = result[1]
            self.status.set_label(f"Approximately {result[1]} USB input reports per second.")

        self.task("Move a stick continuously for 3 seconds…",
                  lambda: self.on_controller(device, lambda c: c.report_rate()), done)

    def input_page(self, page):
        bluetooth = self.bluetooth_pad
        panel = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=1,
                            max_children_per_line=2, column_spacing=10, row_spacing=2)
        panel.add_css_class("panel")
        status_line = box(False, 8)
        connected = self.device or bluetooth
        state = ("Starting monitor…" if self.monitor_requested else "Monitoring paused") if connected else "Connect a controller"
        self.input_state = label(state, "muted")
        self.input_state.set_hexpand(True)
        self.input_start = button("Start monitoring", self.request_input, True)
        self.input_stop = button("Pause", self.pause_input)
        self.input_start.set_sensitive(connected is not None)
        self.input_stop.set_sensitive(False)
        status_line.append(self.input_state)
        status_line.append(self.input_start)
        status_line.append(self.input_stop)
        monitor = box(True, 4)
        monitor.append(status_line)
        panel.append(monitor)
        page.append(panel)
        if bluetooth and bluetooth.mode == "switch":
            motion = box(True, 6, "panel")
            motion.append(label("Motion sensor · X, Y, Z", "section"))
            self.input_motion = label("Start monitoring to see gyro and accelerometer readings.", "muted")
            motion.append(self.input_motion)
            page.append(motion)
        elif bluetooth:
            test = button("Test vibration", lambda _: self.test_vibration(50, 50))
            monitor.append(row("Bluetooth Xbox", test))
        else:
            monitor.append(self.paddle_detection_controls())
            self.usb_input_controls(page, panel)
        self.input_dashboard = InputDashboard(digital_triggers=bool(bluetooth and bluetooth.mode == "switch"))
        page.append(self.input_dashboard)

    def guide_page(self, page):
        page.append(label("Controller shortcuts", "section"))
        page.append(label("Fn is the circle button. Home is the Flydigi logo. Select and Start are View and Menu in the app.",
                          "muted"))
        cards = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE,
                            min_children_per_line=1, max_children_per_line=2, column_spacing=10, row_spacing=10)
        page.append(cards)

        def group(title, entries, note=""):
            card = box(True, 3, "panel")
            card.set_size_request(270, -1)
            card.append(label(title, "section"))
            if note:
                description = label(note, "muted")
                description.set_max_width_chars(38)
                card.append(description)
            for entry in entries:
                card.append(shortcut(*entry))
            cards.append(card)

        group("Power and pairing", (
            (("Home",), "Tap", "Wake or reconnect", "Uses the mode selected on the rear switch."),
            (("Fn", "Home"), "Hold 5 s", "Start pairing", "Wait for rapid flashing. For 2.4 GHz, reinsert the receiver. "
             "For BT or NS, select the pad in Linux Bluetooth settings."),
        ))
        group("Input modes", (
            (("Fn", "D-pad →"), "Hold", "XInput", "White light. Use USB or the receiver to edit profiles in this app."),
            (("Fn", "D-pad ←"), "Hold", "DirectInput", "Blue light. Exposes the controller's native mouse interface over USB."),
            (("Fn", "D-pad ↑"), "Hold", "FlashPlay", "Android touch mapping through Flydigi Game Center in BT mode."),
        ))
        group("Profile slots", (
            (("Fn", key), "Tap together", f"Activate slot {slot}", "")
            for slot, key in enumerate("ABXY", 1)
        ), "Enable Device → Fast Swap Config first. Use the printed face-button letters in every mode.")
        group("Turbo and rear buttons", (
            (("Turbo", "Button"), "Tap together", "Toggle rapid fire", "Then hold the assigned button for repeated presses."),
            (("Turbo", "M1 / M2"), "Hold 1.5 s", "Record or clear a rear button", "Record one input for a remap or several "
             "for a macro. Tap Turbo to finish. Finish an empty recording to clear the assignment."),
        ), "Enable Device → Turbo Function first.")
        group("Motion and maintenance", (
            (("Fn",), "Tap", "Toggle the air mouse", "In DirectInput, M1 and M2 are left and right click."),
            (("Select", "Start", "D-pad ↑"), "Hold 5 s", "Calibrate sticks, triggers and gyro", "Use long trigger travel and "
             "leave the pad flat for the first five seconds. Circle each stick and fully press each trigger twice. "
             "Repeat the shortcut to exit."),
            (("Select", "Start", "Fn"), "Hold 5 s", "Factory reset", "Restores all onboard profiles and clears pairing. "
             "Export any profiles you want to keep before resetting."),
        ))
        group("Keyboard shortcuts", (
            (("Ctrl", "S"), "In the app", "Save to controller", "Writes the loaded profile. Use Make slot active to switch slots."),
            (("Ctrl", "C"), "In the terminal", "Stop the gyro mouse command", "Use this after starting gyro-mouse from a terminal."),
        ))

        for title, entries in (
            ("Connect and test", (
                ("USB or 2.4 GHz", "Set the rear switch to the receiver position. Plug in the receiver or use a data cable, "
                 "wake the pad, then select it in the app. Use XInput for profile and device settings."),
                ("Bluetooth Switch", "Set the rear switch to NS and pair Pro Controller in Linux Bluetooth settings. "
                 "Refresh devices and open Input test for buttons, sticks and all six motion axes."),
                ("Bluetooth Xbox", "Set the rear switch to BT, select XInput, and pair Xbox Wireless Controller. "
                 "Edit the shared PC presets over USB or the receiver."),
            )),
            ("Choose gyro output", (
                ("Stick", "Choose Left stick or Right stick and save the active slot. Hold activates while you press the "
                 "assigned button. Toggle switches gyro on or off."),
                ("Mouse", "Save Mouse in the active XInput slot, then select Start gyro mouse before launching the game."),
                ("Native motion", "Use Bluetooth Switch mode for games that read a Pro Controller's motion sensor. "
                 "To edit an onboard Switch preset, connect in USB XInput, open a Switch slot in Overview, and save it. "
                 "Move the rear switch to NS to use it."),
            )),
        ):
            card = box(True, 8, "panel")
            card.append(label(title, "section"))
            for name, detail in entries:
                card.append(label(name, "shortcut-title"))
                card.append(label(detail, "muted"))
            page.append(card)

        for title, uri in (
            ("Flydigi Direwolf 4 manual", "https://gamepadla.com/upload/manuals/flydigi-direwolf-4.pdf"),
            ("Flydigi button combinations and calibration", "https://flydigi.info/flydigi-direwolf-4/"),
        ):
            manual = Gtk.LinkButton(uri=uri, label=title)
            manual.set_halign(Gtk.Align.START)
            page.append(manual)

    def apply_theme(self):
        palette = self.themes[self.theme]
        self.styles.load_from_data((palette.css() + CSS).encode())
        settings = Gtk.Settings.get_for_display(self.get_display())
        if settings.find_property("gtk-interface-color-scheme") is not None:
            scheme = Gtk.InterfaceColorScheme.DARK if palette.dark else Gtk.InterfaceColorScheme.LIGHT
            settings.set_property("gtk-interface-color-scheme", scheme)
        else:
            settings.set_property("gtk-application-prefer-dark-theme", palette.dark)

    def themes_page(self, page):
        actions = box(False, 8)
        actions.append(button("New custom theme…", lambda _: self.edit_theme(), True))
        edit = button("Edit custom theme…", lambda _: self.edit_theme(self.theme))
        edit.set_sensitive(self.theme not in THEMES)
        actions.append(edit)
        page.append(actions)
        cards = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                            min_children_per_line=1, max_children_per_line=2, column_spacing=12, row_spacing=12)
        page.append(cards)
        group = None
        for key, palette in self.themes.items():
            preview = Gtk.DrawingArea(content_width=210, content_height=60, hexpand=True)
            colors = (palette.base, palette.chrome, palette.surface, palette.overlay, palette.accent)

            def draw(_, cr, width, height, swatches=colors):
                for index, color in enumerate(swatches):
                    rgba = Gdk.RGBA()
                    rgba.parse(color)
                    cr.set_source_rgb(rgba.red, rgba.green, rgba.blue)
                    cr.rectangle(index * width / len(swatches), 0, width / len(swatches), height)
                    cr.fill()

            preview.set_draw_func(draw)
            content = box(True, 10)
            content.append(preview)
            title = label(palette.name, "section")
            title.set_max_width_chars(28)
            content.append(title)
            choice_button = Gtk.ToggleButton(child=content)
            choice_button.add_css_class("panel")
            choice_button.add_css_class("theme-choice")
            choice_button.update_property([Gtk.AccessibleProperty.LABEL], [palette.name])
            if group is not None:
                choice_button.set_group(group)
            else:
                group = choice_button
            choice_button.set_active(key == self.theme)
            choice_button.connect("toggled", self.choose_theme, key, edit)
            cards.append(choice_button)

    def choose_theme(self, choice_button, key, edit):
        if not choice_button.get_active() or key == self.theme:
            return
        try:
            save_theme(key)
        except (OSError, ValueError) as error:
            self.status.set_label(f"Could not save the theme. {error}")
            self.render_page()
            return
        self.theme = key
        self.apply_theme()
        edit.set_sensitive(key not in THEMES)

    def edit_theme(self, key=None):
        palette = self.themes[key or self.theme]
        dialog = Gtk.Dialog(title="Edit custom theme" if key else "New custom theme", transient_for=self,
                            modal=True, default_width=540)
        dialog.add_css_class("station")
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save and apply", Gtk.ResponseType.ACCEPT).add_css_class("accent")
        dialog.set_default_response(Gtk.ResponseType.ACCEPT)
        content = dialog.get_content_area()
        form = box(True, 12, "stage")
        content.append(form)
        name = Gtk.Entry(text=palette.name if key else "", placeholder_text="Theme name", max_length=48,
                         activates_default=True)
        name.update_property([Gtk.AccessibleProperty.LABEL], ["Theme name"])
        form.append(row("Name", name))
        dark = Gtk.Switch(active=palette.dark, valign=Gtk.Align.CENTER)
        dark.update_property([Gtk.AccessibleProperty.LABEL], ["Use dark GTK controls"])
        form.append(row("Use dark GTK controls", dark))
        grid = Gtk.Grid(column_homogeneous=True, column_spacing=16, row_spacing=8)
        form.append(grid)
        values = {}
        roles = {
            "base": "Window background", "chrome": "Header and sidebar", "surface": "Cards and buttons",
            "overlay": "Selected controls", "border": "Borders", "text": "Primary text", "muted": "Secondary text",
            "accent": "Accent and highlights", "on_accent": "Text on accent", "success": "Active input",
            "warning": "Warnings", "error": "Errors",
        }
        for index, (role, title) in enumerate(roles.items()):
            value = getattr(palette, role)
            rgba = Gdk.RGBA()
            rgba.parse(value)
            picker = Gtk.ColorButton(rgba=rgba, use_alpha=False, title=title)
            picker.update_property([Gtk.AccessibleProperty.LABEL], [f"Pick {title.lower()} color"])
            field = Gtk.Entry(text=value, width_chars=8, max_length=7, activates_default=True)
            field.update_property([Gtk.AccessibleProperty.LABEL], [f"{title} hex color"])
            values[role] = field

            def reflect_hex(entry, color_button):
                color = Gdk.RGBA()
                if HEX_COLOR.fullmatch(entry.get_text()) and color.parse(entry.get_text()):
                    color_button.set_rgba(color)

            def reflect_color(color_button, entry):
                color = color_button.get_rgba()
                entry.set_text("#{:02x}{:02x}{:02x}".format(*(round(value * 255) for value in
                                                           (color.red, color.green, color.blue))))

            field.connect("changed", reflect_hex, picker)
            picker.connect("color-set", reflect_color, field)
            grid.attach(row(title, field, picker), index % 2, index // 2, 1, 1)
        feedback = label("", "error-text")
        form.append(feedback)

        def response(_, result):
            if result == Gtk.ResponseType.ACCEPT:
                try:
                    theme = Theme(name.get_text(), dark.get_active(), **{
                        role: field.get_text().strip() for role, field in values.items()
                    })
                    saved = save_custom_theme(theme, key)
                    save_theme(saved)
                except (OSError, ValueError) as error:
                    feedback.set_label(str(error))
                    return
                self.themes = available_themes()
                self.theme = saved
                self.apply_theme()
                self.render_page()
                self.status.set_label("Custom theme saved.")
            dialog.destroy()

        dialog.connect("response", response)
        dialog.present()

    def usb_input_controls(self, page, panel):
        rate = self.stream_rate if self.stream_running else self.report_rate_result.get(self.device)
        self.input_rate = label(f"Measured · {rate} reports/s" if rate else "Measured · —", "muted")
        measure = button("Measure report rate", self.test_rate)
        measure.set_sensitive(self.device is not None and not self.stream_running)
        rate_line = box(False, 8)
        rates = box(True, 3)
        rates.set_hexpand(True)
        rates.append(label(self.polling_rate_label(), "muted"))
        rates.append(self.input_rate)
        rate_line.append(rates)
        rate_line.append(measure)
        panel.append(rate_line)
        vibration = Gtk.Expander(label="Vibration", expanded=self.input_vibration_open)
        vibration.connect("notify::expanded", lambda expander, _: setattr(
            self, "input_vibration_open", expander.get_expanded()
        ))
        vibration_section = box(True, 10)
        self.vibration_controls(vibration_section, vibration)
        vibration.set_child(vibration_section)
        page.append(vibration)

    def request_input(self, *_):
        self.monitor_requested = True
        self.sync_live_input()

    def pause_input(self, *_):
        self.monitor_requested = False
        self.stop_input()
        if self.stream_kind == "paddles":
            self.stop_stream()

    def start_input(self, *_):
        if self.pages.get_visible_child_name() != "Input test":
            return
        self.stop_input()
        bluetooth = self.bluetooth_pad
        if self.busy or not (self.device or bluetooth):
            self.input_state.set_label("Connect a controller and finish any running operation.")
            return
        if not self.open_input(self.input_dashboard.set_input, self.input_state.set_label, self.pause_monitor):
            return
        if bluetooth and bluetooth.mode == "switch":
            self.input_motion.set_label("No motion input node. Reconnect in Switch mode.")
            if bluetooth.motion:
                try:
                    self.motion_sensor = SwitchMotion(bluetooth.motion)
                except OSError:
                    self.input_motion.set_label("Cannot open the motion sensor. Check input permissions.")
                except DeviceError as error:
                    self.input_motion.set_label(str(error))
                else:
                    self.input_motion.set_label("Move the controller to test the motion sensor.")
        state = {"gyro": "Gyro gamepad", "paddles": "M1/M2 detection", None: "Linux controller"}
        self.input_state.set_label(f"Live · {bluetooth.connection_label if bluetooth else state[self.stream_kind]}")
        self.input_state.add_css_class("live-indicator")
        self.input_start.set_sensitive(False)
        self.input_stop.set_sensitive(True)

    def open_input(self, show_input, show_error=None, paused=None):
        device = self.device or self.bluetooth_pad
        if self.busy or not device:
            return False
        try:
            self.joystick = Joystick(device, virtual=self.stream_running)
        except (DeviceError, OSError) as error:
            if show_error:
                show_error(str(error))
            return False
        self.show_input, self.input_error, self.input_paused = show_input, show_error, paused
        self.live_input = InputState()
        if self.stream_running:
            self.accept_input(self.paddle_events())
        GLib.timeout_add(16, self.poll_input, self.joystick)
        return True

    def accept_input(self, events):
        self.live_input.update(events)
        self.show_input(self.live_input)

    def poll_input(self, joystick):
        if self.joystick is not joystick:
            return GLib.SOURCE_REMOVE
        try:
            events = joystick.events()
            if events:
                self.accept_input(events)
        except (DeviceError, OSError) as error:
            show_error = self.input_error
            self.stop_input()
            if show_error:
                show_error(str(error))
            return GLib.SOURCE_REMOVE
        if self.motion_sensor:
            try:
                readout = self.motion_sensor.readout(monotonic())
            except (DeviceError, OSError) as error:
                self.motion_sensor.close()
                self.motion_sensor = None
                self.input_motion.set_label(str(error))
            else:
                if readout is not None and readout != self.input_motion.get_text():
                    self.input_motion.set_label(readout)
        return GLib.SOURCE_CONTINUE

    def stop_input(self, *_):
        if self.motion_sensor:
            self.motion_sensor.close()
            self.motion_sensor = None
            self.input_motion.set_label("Start monitoring to see gyro and accelerometer readings.")
        if self.joystick:
            self.joystick.close()
            self.joystick = None
            self.show_input(InputState())
            if self.input_paused:
                self.input_paused()
            self.show_input = self.input_error = self.input_paused = None

    def pause_monitor(self):
        self.input_state.remove_css_class("live-indicator")
        self.input_state.set_label("Monitoring paused")
        self.input_start.set_sensitive(bool(self.device or self.bluetooth_pad))
        self.input_stop.set_sensitive(False)


def run(demo=False):
    GLib.set_application_name(APP_NAME)
    app = Gtk.Application(application_id="org.flydigiconfig.FlydigiConfig", flags=Gio.ApplicationFlags.NON_UNIQUE)

    def activate(application):
        display = Gdk.Display.get_default()
        if display is None:
            print(f"{APP_NAME} needs an active graphical Linux session.")
            application.quit()
            return
        Station(application, demo).present()

    app.connect("activate", activate)
    return app.run([])
