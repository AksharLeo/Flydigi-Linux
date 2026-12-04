# SPDX-License-Identifier: GPL-3.0-only
"""Application update controls, separate from controller firmware updates."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

from gi.repository import Gio, GLib, Gtk

from flydigi_linux import APP_NAME, APP_VERSION

from .updates import (
    RELEASES_URL, Settings, UpdateError, fetch_latest, install_appimage, is_newer, load_settings,
    save_settings, writable_appimage,
)


class AppUpdates:
    def __init__(self, parent):
        self.parent = parent
        self.settings = load_settings()
        self.target = writable_appimage(APP_VERSION) if not parent.demo else None
        self.release = None
        self.installed = None
        self.notified = None
        self.message = "Check GitHub for the latest application release."
        self.busy = False
        self.closed = Event()
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="app-update")
        self.window = None
        parent.connect("destroy", lambda _: self.close())
        self.button = Gtk.Button(label="Updates")
        self.button.connect("clicked", lambda _: self.show())
        self.timer = None
        if APP_VERSION and not parent.demo:
            GLib.idle_add(self.background_check)
            self.timer = GLib.timeout_add_seconds(6 * 60 * 60, self.background_check, True)

    def background_check(self, repeat=False):
        if self.settings.check:
            self.check(manual=False)
        return repeat and not self.closed.is_set()

    def show(self):
        if self.window is None:
            self.window = Gtk.Window(title="Application updates", transient_for=self.parent, modal=True,
                                     destroy_with_parent=True, hide_on_close=True, default_width=490)
            self.window.add_css_class("station")
            panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
            panel.add_css_class("stage")
            self.window.set_child(panel)
            version = Gtk.Label(label=f"Installed version · {APP_VERSION or 'Source checkout'}", xalign=0)
            version.add_css_class("section")
            panel.append(version)
            self.status = Gtk.Label(xalign=0, wrap=True)
            self.status.add_css_class("muted")
            panel.append(self.status)

            self.check_switch = Gtk.CheckButton(label="Check automatically while the app is open",
                                                active=self.settings.check)
            self.auto_switch = Gtk.CheckButton(label="Install AppImage updates automatically",
                                               active=self.settings.auto_install)
            self.check_switch.connect("toggled", self.change_settings)
            self.auto_switch.connect("toggled", self.change_settings)
            self.restoring_settings = False
            panel.append(self.check_switch)
            panel.append(self.auto_switch)
            detail = ("Updates take effect the next time you open the AppImage." if self.target else
                      "Use GitHub Releases to download updates for this installation.")
            panel.append(Gtk.Label(label=detail, xalign=0, wrap=True))

            buttons = Gtk.Box(spacing=8)
            self.check_button = Gtk.Button(label="Check now")
            self.check_button.connect("clicked", lambda _: self.check())
            buttons.append(self.check_button)
            self.install_button = Gtk.Button(label="Install update")
            self.install_button.add_css_class("accent")
            self.install_button.connect("clicked", lambda _: self.install())
            buttons.append(self.install_button)
            self.release_button = Gtk.LinkButton(uri=RELEASES_URL, label="GitHub Releases")
            buttons.append(self.release_button)
            panel.append(buttons)
        self.refresh()
        self.window.present()

    def change_settings(self, _):
        if self.restoring_settings:
            return
        settings = Settings(self.check_switch.get_active(), self.auto_switch.get_active())
        try:
            save_settings(settings)
        except OSError as error:
            self.restoring_settings = True
            self.check_switch.set_active(self.settings.check)
            self.auto_switch.set_active(self.settings.auto_install)
            self.restoring_settings = False
            self.message = f"Could not save update preferences. {error}"
            self.refresh()
            return
        self.settings = settings
        self.refresh()
        if settings.check and self.target and settings.auto_install and self.can_install():
            self.install()

    def has_update(self):
        return self.release is not None and is_newer(self.release, APP_VERSION)

    def can_install(self):
        return bool(not self.busy and not self.installed and self.target and self.has_update() and self.release.appimage)

    def refresh(self):
        self.button.set_label("Update installed" if self.installed else "Update available" if self.has_update() else "Updates")
        if self.installed or self.has_update():
            self.button.add_css_class("accent")
        else:
            self.button.remove_css_class("accent")
        if self.window is None:
            return
        self.status.set_label(self.message)
        self.check_button.set_sensitive(not self.busy and not self.installed)
        self.install_button.set_visible(self.target is not None)
        self.install_button.set_sensitive(self.can_install())
        self.check_switch.set_sensitive(APP_VERSION is not None and not self.busy)
        self.auto_switch.set_sensitive(bool(self.target and self.settings.check and not self.busy))
        self.release_button.set_uri(self.release.page if self.release else RELEASES_URL)

    def submit(self, message, work, done):
        if self.busy or self.closed.is_set():
            return
        self.busy = True
        self.message = message
        self.refresh()

        def finish(future):
            if self.closed.is_set():
                return GLib.SOURCE_REMOVE
            self.busy = False
            try:
                done(future.result())
            except (OSError, UpdateError, ValueError) as error:
                self.message = f"Update could not be completed. {error}"
            self.refresh()
            return GLib.SOURCE_REMOVE

        future = self.worker.submit(work)
        future.add_done_callback(lambda result: GLib.idle_add(finish, result))

    def check(self, manual=True):
        if self.installed:
            return

        def done(release):
            self.release = release
            if APP_VERSION is None:
                self.message = f"Latest release · {release.version}"
            elif not self.has_update():
                self.message = "Flydigi-Linux is up to date."
            elif self.target and release.appimage is None:
                self.message = f"Version {release.version} is available. GitHub did not provide a verified AppImage."
            else:
                self.message = f"Version {release.version} is available."
                if self.settings.check and self.settings.auto_install and self.can_install():
                    self.install()
                    return
            if not manual and self.has_update() and self.notified != release.version:
                self.notify("Flydigi-Linux update available", self.message)
                self.notified = release.version

        self.submit("Checking for a new release…", fetch_latest, done)

    def install(self):
        if not self.can_install():
            return
        release = self.release

        def work():
            install_appimage(self.target, release, APP_VERSION, self.closed.is_set)

        def done(_):
            self.installed = release.version
            self.message = f"Version {release.version} is installed. Reopen Flydigi-Linux to use it."
            self.notify("Flydigi-Linux update installed", self.message)

        self.submit("Downloading and verifying the AppImage…", work, done)

    def notify(self, title, message):
        def connected(_, result):
            try:
                connection = Gio.bus_get_finish(result)
            except GLib.Error:
                return
            if not self.closed.is_set():
                # The desktop service also supports standalone AppImages without an installed desktop entry.
                service = "org.freedesktop.Notifications"
                connection.call(service, "/org/freedesktop/Notifications", service, "Notify",
                                GLib.Variant("(susssasa{sv}i)", (APP_NAME, 0, "", title, message, [], {}, -1)),
                                None, Gio.DBusCallFlags.NONE, 2000, None, None)

        Gio.bus_get(Gio.BusType.SESSION, None, connected)

    def close(self):
        if self.closed.is_set():
            return
        self.closed.set()
        if self.timer:
            GLib.source_remove(self.timer)
        self.worker.shutdown(wait=False, cancel_futures=True)
