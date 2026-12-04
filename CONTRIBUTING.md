# Development

Run these from the repository root with the system Python.

```sh
/usr/bin/python3 -m flydigi_linux demo
/usr/bin/python3 -m unittest discover -s tests -v
```

The demo lets you exercise profile editing without opening USB hardware. Unit tests cover profile encoding, protocol transactions, and motion decoding.

## Firmware CLI

The desktop workflow and hardware precautions are in the [firmware guide](docs/FIRMWARE.md). From the repository root, these commands exercise the firmware feature directly.

```sh
/usr/bin/python3 -m flydigi_linux firmware check
/usr/bin/python3 -m flydigi_linux firmware install --yes
/usr/bin/python3 -m flydigi_linux firmware recover --port 1-2
```

Replace `1-2` with the port recorded for pending recovery. With a native package, use `flydigi-linux` as the launcher.

## Build a release

On x86_64 Linux with Docker, curl, tar, and sha256sum, run the build script from the repository root. It stages the portable runtime in Debian 12, uses a checksum-verified AppImage tool, and builds the native Debian and Fedora-style RPM packages. The artifacts go in `dist/`.

```sh
sh packaging/build-release.sh 0.1.2
cd dist
./Flydigi-Linux-0.1.2-x86_64.AppImage --appimage-extract-and-run demo
```

The AppImage and portable archive include runtime license notices and a Debian package and source-version manifest in `usr/share/licenses/`. The corresponding Debian sources are available from the [Debian source archive](https://sources.debian.org/). The native packages pull their runtime dependencies from the distribution's package manager.

Publish the AppImage under the filename produced by the build script, for example `Flydigi-Linux-0.4.0-x86_64.AppImage` on tag `v0.4.0`. The application updater matches that name and uses the SHA-256 digest published for the asset by GitHub. Package builds embed the release version and expose it through `--version`.

## Code layout

- `flydigi_linux/` is the public launcher and holds the app name.
- `direwolf/usb.py` discovers the Direwolf 4 and handles USB access. `direwolf/protocol.py` reads device status and implements onboard profile transactions. `direwolf/profile.py` edits the Direwolf 4 profile format.
- `direwolf/gui.py`, `direwolf/widgets.py`, and `direwolf/controller_art.py` make up the GTK interface. `direwolf/input.py` handles Linux input and force feedback. `direwolf/gyro.py` relays raw input to a virtual gamepad and can drive a virtual mouse.

## Adding a controller

Record the model ID, firmware, USB identity, and connection mode you tested. Verify discovery and read-only identification before implementing writes. A shared profile format can help with field decoding, while USB commands, model-specific options, and save behavior still need independent verification.

When testing writes on hardware, start with a reversible change, compare a fresh readback, and confirm that the previous active slot is restored. Record the results in [RESEARCH.md](RESEARCH.md). Capture only the protocol bytes needed for a fixture and omit device-specific IDs or personal profile contents.
