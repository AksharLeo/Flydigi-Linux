# SPDX-License-Identifier: GPL-3.0-only
"""Run the desktop app or inspect the controller from a terminal."""

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

from flydigi_linux import APP_NAME, APP_VERSION

from direwolf.firmware import INSTALL_WARNING
from direwolf.protocol import Controller
from direwolf.usb import DeviceError, USB, discover


def main():
    parser = argparse.ArgumentParser(prog="flydigi-linux", description=f"{APP_NAME}. Current device support: Direwolf 4.")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {APP_VERSION or 'development'}")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("gui", help="open the GTK desktop app")
    commands.add_parser("demo", help="open the app with an offline sample profile")
    commands.add_parser("list", help="show matching USB controllers and access")
    probe = commands.add_parser("probe", help="read model, firmware, battery and active PC slot")
    dump = commands.add_parser("dump", help="read one raw onboard profile")
    dump.add_argument("slot", type=int, choices=range(1, 5))
    dump.add_argument("output", type=Path)
    gyro = commands.add_parser("gyro-mouse", help="run XInput gyro mouse and gamepad output")
    firmware = commands.add_parser("firmware", help="check, install, or recover controller firmware",
                                   epilog=INSTALL_WARNING)
    firmware.add_argument("action", choices=("check", "install", "recover"))
    firmware.add_argument("--yes", action="store_true", help="confirm installation on the wired controller")
    for command in (probe, dump, gyro, firmware):
        command.add_argument("--port", help="USB port from the list command")
    args = parser.parse_args()
    try:
        if args.command in (None, "gui", "demo"):
            try:
                from direwolf.gui import run
            except (ImportError, ValueError) as error:
                raise DeviceError("The desktop app requires GTK 4, PyGObject, and Pycairo for this Python interpreter.") from error
            return run(demo=args.command == "demo")

        if args.command == "firmware" and args.action == "recover":
            from direwolf.firmware import pending_ports, recover

            ports = [port for port in pending_ports() if args.port in (None, port)]
            if len(ports) != 1:
                raise DeviceError("Select a USB port with pending firmware recovery using --port.")
            _, identity = recover(ports[0])
            print(f"Controller responsive in XInput · firmware {identity.firmware}")
            return 0

        devices = discover()
        if args.command == "list":
            for device in devices:
                access = "ready" if os.access(device.node, os.R_OK | os.W_OK) else "USB access unavailable"
                print(f"{device.port}   {device.product}   {device.node}   {access}")
            if not devices:
                print("No Direwolf 4 found in USB XInput mode.")
            return 0

        matches = [device for device in devices if args.port in (None, device.port)]
        if len(matches) != 1:
            raise DeviceError("Connect one Direwolf 4 in USB XInput mode, or select it with --port.")
        if args.command == "firmware":
            from direwolf.firmware import can_install, check_update, install, validate_connection

            device = matches[0]
            with USB(device) as transport:
                identity = Controller(transport).identify()
            if args.action == "install":
                validate_connection(identity)
            offer = check_update(identity)
            if not offer:
                print(f"Flydigi offered no controller update for firmware {identity.firmware}.")
                return 0
            supported = can_install(identity, offer)
            print(f"Flydigi offers {identity.firmware} → {offer.version} for model {identity.model}.")
            if offer.notes:
                print(offer.notes)
            if args.action == "check":
                print("Linux installation verified." if supported else "Linux installation is unverified for this transition.")
                return 0
            print(f"Warning: {INSTALL_WARNING}", file=sys.stderr)
            if not args.yes:
                raise DeviceError("Pass --yes to confirm installation.")
            _, updated = install(device, identity, offer, lambda message: print(message, flush=True))
            print(f"Verified firmware {updated.firmware} in USB XInput.")
            return 0
        if args.command == "gyro-mouse":
            from threading import Event
            from direwolf.gyro import run_gyro_mouse

            def ready(slot, activation):
                print(f"Gyro mouse and gamepad active · slot {slot + 1} · {activation}. Ctrl+C to stop.", flush=True)

            try:
                run_gyro_mouse(matches[0], Event(), ready)
            except KeyboardInterrupt:
                pass
            return 0

        with USB(matches[0]) as transport:
            controller = Controller(transport)
            identity = controller.identify()
            if args.command == "probe":
                info = asdict(identity)
                info["battery_level"] = identity.battery_level
                info["battery_percent_estimate"] = identity.battery_percent
                info["battery_charging"] = identity.battery_charging
                info["battery_full"] = identity.battery_full
                info["battery_likely_full"] = identity.battery_likely_full
                info["battery_low"] = identity.battery_low
                try:
                    info["active_slot"] = controller.active_slot() + 1
                except DeviceError as error:
                    info["active_slot_error"] = str(error)
                print(json.dumps(info, indent=2))
            else:
                data = controller.inspect_profile(args.slot - 1)
                with args.output.open("xb") as file:
                    file.write(data)
                print(f"Saved {len(data)} bytes from slot {args.slot} to {args.output}")
    except (DeviceError, OSError, ValueError) as error:
        print(f"{APP_NAME}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
