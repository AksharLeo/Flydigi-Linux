# Direwolf 4 protocol research

| Source | Finding and how it applies |
| --- | --- |
| [Flydigi's Direwolf 4 manual](https://gamepadla.com/upload/manuals/flydigi-direwolf-4.pdf) | Vendor scope includes controller/keyboard/mouse remaps, turbo, button and stick macros, gyro-to-stick/mouse, stick curves, and joystick/trigger/gyro calibration. |
| [pipe01/flydigictl](https://github.com/pipe01/flydigictl) and [SuJerry01/flydigictl](https://github.com/SuJerry01/flydigictl) | Earlier Linux configuration work for Vader 3 Pro and related legacy models. Its Linux USB transport and protocol split are useful precedents. The published compatibility list does not establish Direwolf 4 support. |
| [OpenFlydigi](https://github.com/mkaliaha/openflydigi) and [its profile findings](https://github.com/mkaliaha/openflydigi/blob/main/docs/findings-profile-blob.md) | Covers newer Flydigi devices using a different HID transport. Its independently documented v3.1 mapping schema explains the Direwolf 4's overlapping 840-byte format, including five inline macros, 10 ms timing, repeat intervals, and the nine-sample stick curve banks. Its newer command numbers are not interchangeable with legacy XInput. |
| [flugdiggi](https://github.com/paulmiro/flugdiggi) | Same legacy USB XInput family on Vader 4 Pro. Documents temporary kernel driver detachment, reply suppression, selection side effects, partial writes, flash reload and verification. |
| [Space Station for Mac protocol](https://github.com/uiltonlopes/flydigi-space-station-mac/blob/main/docs/protocol.md) and [Space Station 4 analysis](https://github.com/uiltonlopes/flydigi-space-station-mac/blob/main/docs/spacestation4-analysis.md) | Provides model IDs, commands, framing and profile field offsets. Measurements primarily concern Apex 4. |
| [flydigi-apex4-linux](https://github.com/Jackwmtr/flydigi-apex4-linux/blob/master/docs/PROTOCOL.md) | Measures DInput reports and gyro on Apex 4. Sensor scales require Direwolf 4 measurements before they can be used for this controller. |

## Measured on the connected Direwolf 4

- The receiver presents USB ID `045e:028e` with manufacturer `Flydigi` and product `Flydigi Direwolf 4`. Interface 0 has interrupt endpoints `0x05` and `0x81`. The USB rule checks both strings because the VID/PID is shared with other controllers.
- A legacy XInput heartbeat confirms SKU 132, firmware 7.2.3.9, connection byte 0, motion sensor byte 6, and slot state. All four PC profiles have an 840-byte v3.1 layout starting `01 03 54`.
- Over a USB cable the same unit reported connection byte 1 and battery byte `0x12`. The classic XInput heartbeat parser uses the high nibble for charging and the low nibble for the 0–5 level. The wired sample decodes as charging at approximately 40%. [OpenFlydigi battery field findings](https://github.com/mkaliaha/openflydigi/blob/main/docs/device-settings.md#battery-a-05-level-and-no-finer-figure)
- At high charge the receiver reported `0x04`, and the wired controller reported `0x14` while charging. Both samples report level 4 out of 5. Neither carries the full-charge flag documented for Flydigi battery status. [Flydigi battery protocol measurements](https://github.com/uiltonlopes/flydigi-space-station-mac/blob/main/docs/adding-a-controller.md)
- With the full-charge light green, model 132 on firmware 7.2.3.9 reported `0x04` across three wired heartbeats. The charging flag cleared while the level remained at four bars. That wired combination supports a likely-full label, with the measured level preserved.
- Loading another slot can select it. An apply command may change the active profile even when the receiver suppresses the reply. The app verifies selection and restores the original slot after a temporary operation.
- The Direwolf 4 has a controller-wide preset-switching setting, disabled by default. Static analysis of Space Station 4.2.0.9's XInput quick-switch command identified `A5 A2 <0|1>` and the enabled byte at raw reply offset 21 of the `A5 50 07` settings query. Both values were verified by readback on model 132, firmware 7.2.3.9. Reading all four slots returned distinct saved profiles. [Flydigi's Direwolf 4 manual](https://gamepadla.com/upload/manuals/flydigi-direwolf-4.pdf)
- Partial writes start at an absolute parcel number and carry relative parcel indices, starting at zero. The data acknowledgement contains the next relative index and echoed data. The save command takes a new little-endian revision.
- The `A5 50 02 <slot>` revision reply contains the two revision bytes followed by a zero byte on all four slots. The app compares the returned revision with the profile it just read before writing.
- Reading a profile between the RAM write and flash commit caused the first save test to fail after reselecting. Sending the commit directly after acknowledged parcels persisted a one-character edit. The flash revision advances even after restoring the original contents.
- Profile reads can drop parcels. The receiver was measured sending parcels about 30 ms apart, so a complete 84-parcel read can take about 2.5 seconds. The reader collects missing parcels across bounded retries, lets each reply finish, and fails on conflicting duplicates.

- Standby moved between 15 and 10 minutes. Polling changed from code 1 (1000 Hz) to 2 (500 Hz). Polling changes re-enumerate the receiver. The original settings were read back after restoration. The input inspector opened the xpad evdev axes, and a three-second USB test measured about 961 reports/s at the 1000 Hz setting.

## XInput gyro and native DirectInput mouse

- DirectInput exposes a separate HID mouse interface with relative X/Y axes. Linux observed actual relative events from it during the mode check.
- On the tested receiver in XInput mode, the saved mouse profile carried motion in the vendor tail of the 32-byte gamepad reports at the 1000 Hz setting. Bytes 14–16 use the [legacy Flydigi two-axis packing](https://github.com/uiltonlopes/flydigi-space-station-mac/blob/main/docs/protocol.md#9-live-input-in-dinput-mode-report-id-4) and are outside the standard xpad report fields.
- The XInput bridge consumes those rates and preserves the standard controller fields through a Linux virtual gamepad. It publishes gyro mouse motion through a separate relative device using [Linux uinput](https://www.kernel.org/doc/html/latest/input/uinput.html). The live check measured 960 reports/s, emitted 138 mouse updates in a second of movement, and verified xpad was restored afterwards.

## Factory profile settings

Space Station 4.2.0.9 includes `Configs/Controller/fp4/default/default_mapping_<model>.dat`. The four profile records for SKUs 132, 146, 147, and 148 contain the same settings, apart from the slot titles. The Linux restore action reconstructs the setting fields from those presets and preserves the current name, revision, and reserved fields. The [Space Station protocol analysis](https://github.com/uiltonlopes/flydigi-space-station-mac/blob/main/docs/spacestation4-analysis.md) and [OpenFlydigi preset format reference](https://github.com/mkaliaha/openflydigi/blob/main/tools/mapping_bean.py) were used to decode and verify the preset.
