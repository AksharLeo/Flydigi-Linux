# Flydigi-Linux

Configure your **Flydigi Direwolf 4 on Linux** with a native GTK 4 app. Edit onboard profiles, remap buttons, tune sticks and triggers, use gyro mouse, and test inputs.

Tested on Direwolf 4 model **132** over USB and the 2.4 GHz receiver in **XInput** mode. Edit both PC and Switch presets through XInput. **Input test** also monitors Bluetooth **Switch** motion input and Bluetooth **Xbox** buttons, sticks and triggers.

## Install

Download a package from the [latest release](https://github.com/AksharLeo/Flydigi-Linux/releases/latest).

| Package | Quick start |
| --- | --- |
| Debian or Ubuntu | `sudo apt install ./flydigi-linux_*_all.deb` |
| Fedora | `sudo dnf install ./flydigi-linux-*.noarch.rpm` |
| AppImage | `chmod +x Flydigi-Linux-*.AppImage`, then run `./Flydigi-Linux-*.AppImage`. |
| Portable archive | Extract it, open the extracted folder, and run `./AppRun`. |

Native packages install the udev rules. Reconnect the controller after installation. If the AppImage or portable build reports a USB permissions error, install the rule included with the release. [USB permissions setup](docs/USER-GUIDE.md#usb-permissions-for-portable-builds)

With a native package, run `flydigi-linux demo` to try the app without hardware.

Open **Guide** for connection steps, gyro modes and controller shortcuts. **Themes** starts with neutral Dark and also includes Slate, Catppuccin Mocha, AMOLED and Light. Choose **New custom theme** to build a palette from the active theme.

Use **Manage backups** to rename or pin profiles you want to keep. Each slot keeps its five newest unpinned backups. [User guide](docs/USER-GUIDE.md) · [Build and test instructions](CONTRIBUTING.md)

## Application updates

Open **Updates** in the title bar to check for a new release or turn automatic checks on or off. A writable AppImage can install updates in place after verifying GitHub's SHA-256 digest. Automatic installation is optional. Reopen the AppImage to use the new version. For Debian, RPM and portable builds, use the GitHub Releases link in the update window to get the matching package.

## Firmware updates

Open **Check for firmware updates** in **Overview** or **Device**. Installation requires a direct USB data cable and is verified for model **132**, from **7.2.3.9** to **7.2.4.0**. Save any profile edits first. The updater backs up the four PC profiles before flashing.

> [!WARNING]
> An interrupted update can leave the controller unresponsive. Automatic firmware rollback is unavailable. Charge the controller to at least 40% and keep the cable connected, the computer awake and on stable power, and the updater open until verification finishes.

If recovery is pending after an interruption, reconnect the same controller to the same USB port and choose **Recover USB mode** in **Overview** or **Device**. If it still boots the old firmware, choose **Check for firmware updates** to retry. [Firmware guide and packaged app commands](docs/FIRMWARE.md)

## References

- Flydigi hardware and support. [Direwolf 4 manual](https://gamepadla.com/upload/manuals/flydigi-direwolf-4.pdf) · [Firmware update guidance](https://flydigiglobal.helplook.com/docs/Updates-Maintenance) · [Space Station](https://shops.flydigi.com/pages/game-center)
- Firmware and USB protocol research. [Space Station API analysis](https://github.com/uiltonlopes/flydigi-space-station-mac/blob/main/docs/spacestation4-analysis.md#6-firmware) · [Apex 4 firmware research](https://github.com/uiltonlopes/flydigi-space-station-mac/blob/main/docs/firmware-update.md)
- Community interoperability projects. [OpenFlydigi](https://github.com/mkaliaha/openflydigi) · [flydigictl](https://github.com/pipe01/flydigictl) · [flugdiggi](https://github.com/paulmiro/flugdiggi) · [flydigi-apex4-linux](https://github.com/Jackwmtr/flydigi-apex4-linux)
- More project details. [Hardware research](RESEARCH.md) · [Credits](CREDITS.md)

## License

This independent project was written primarily with OpenAI Codex under human direction and tested on real hardware. [GPL-3.0-only](LICENSE) · [Credits and third-party notices](CREDITS.md)
