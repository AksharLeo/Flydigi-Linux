# Credits

**Flydigi Config for Linux is an AI-made project.** OpenAI Codex wrote most of the code and documentation with human direction. The project owner supplied the controller, tested behavior on real hardware, and guided the feature and interface decisions.

## Protocol research

- **mkaliaha and OpenFlydigi contributors** documented the v3.1 profile format, including button mappings, macros, stick curve samples, and battery fields. The preset tooling also helped verify the Direwolf 4 factory settings. [OpenFlydigi](https://github.com/mkaliaha/openflydigi) · [Profile format](https://github.com/mkaliaha/openflydigi/blob/main/docs/findings-profile-blob.md) · [Battery findings](https://github.com/mkaliaha/openflydigi/blob/main/docs/device-settings.md#battery-a-05-level-and-no-finer-figure)
- **pipe01, SuJerry01, and flydigictl contributors** provided examples of Linux USB transport and protocol organization for earlier Flydigi controllers. [flydigictl by pipe01](https://github.com/pipe01/flydigictl) · [SuJerry01’s fork](https://github.com/SuJerry01/flydigictl)
- **paulmiro and flugdiggi contributors** documented related legacy XInput transactions, including temporary driver detachment, reply suppression, partial profile writes, and flash verification. [flugdiggi](https://github.com/paulmiro/flugdiggi)
- **uiltonlopes and Flydigi Space Station for Mac contributors** documented legacy XInput framing, model IDs, and motion packing. The project’s Space Station analysis also helped cross-check the profile layout. [Protocol notes](https://github.com/uiltonlopes/flydigi-space-station-mac/blob/main/docs/protocol.md) · [Space Station analysis](https://github.com/uiltonlopes/flydigi-space-station-mac/blob/main/docs/spacestation4-analysis.md)
- **Jackwmtr and flydigi-apex4-linux contributors** provided a reference for DirectInput reporting and motion measurements on the Apex 4. [Protocol notes](https://github.com/Jackwmtr/flydigi-apex4-linux/blob/master/docs/PROTOCOL.md)
- **Flydigi** provides the controller, the Direwolf 4 appearance and control reference, and the Space Station factory presets used to check restore defaults. The controller illustration here was drawn for this project using the manual as a reference. [Direwolf 4 manual](https://gamepadla.com/upload/manuals/flydigi-direwolf-4.pdf) · [Flydigi Space Station](https://shops.flydigi.com/pages/game-center)

The projects above served as research and interoperability references. This repository contains its own implementation and original illustrations. The factory-default logic encodes setting values verified against Space Station. Flydigi’s software, manuals, trademarks, and artwork remain subject to their respective owners’ terms.

## Runtime projects

Thanks to the maintainers of Debian, Python, GTK 4, PyGObject, Cairo and Pycairo, libusb, python-evdev, and the Linux input subsystem, including xpad and uinput.

The AppImage includes Debian runtime package notices and a source-version manifest under `usr/share/licenses/`. The embedded AppImage runtime has its own MIT notice and links to its statically linked dependencies’ licenses. [Bundled runtime notice](packaging/appimage/APPIMAGE-RUNTIME-LICENSE.txt) · [Runtime source used for v0.1.0](https://github.com/AppImage/type2-runtime/tree/caf24f9) · [Debian source archive](https://sources.debian.org/)
