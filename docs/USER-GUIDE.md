# Flydigi-Linux user guide

See the [README](../README.md) for a quick start and the [firmware guide](FIRMWARE.md) for update and recovery instructions.

## Download and install

Download a package from the [latest GitHub release](https://github.com/AksharLeo/Flydigi-Linux/releases/latest), then open a terminal in your download folder. If the folder contains multiple versions of the same package, replace the filename pattern with the exact filename you downloaded. GitHub provides a SHA-256 digest for each release asset.

| Format | Run or install |
| --- | --- |
| Debian and Ubuntu `.deb` | `sudo apt install ./flydigi-linux_*_all.deb` |
| Fedora `.rpm` | `sudo dnf install ./flydigi-linux-*.noarch.rpm` |
| Portable `.tar.gz` | `tar -xzf Flydigi-Linux-*-x86_64.tar.gz`. Run `./AppRun` from the extracted folder. |
| AppImage | Mark the file executable and run it as shown below. |

The native packages install the desktop launcher, the `flydigi-linux` command, and the Direwolf 4 USB permissions rule. Installing them replaces the older `flydigi-config` package. Reconnect your controller or receiver after installing. The AppImage and portable archive bundle Python, GTK 4, libusb, and evdev and target x86_64 Linux with glibc 2.36 or later. The archive can run directly after extraction.

```sh
chmod +x Flydigi-Linux-*-x86_64.AppImage
./Flydigi-Linux-*-x86_64.AppImage
```

Use `demo` as an argument to try the app without a controller. If your system has no FUSE support, run the AppImage with `--appimage-extract-and-run` or use the portable archive.

### USB permissions for portable builds

If the AppImage or portable build reports a USB permissions error, open a terminal in the folder containing the downloaded rule. [Download 70-direwolf-station.rules](https://github.com/AksharLeo/Flydigi-Linux/releases/latest/download/70-direwolf-station.rules)

```sh
sudo install -m 644 ./70-direwolf-station.rules /etc/udev/rules.d/70-direwolf-station.rules
sudo udevadm control --reload-rules
```

Reconnect the controller or receiver after reloading the rules.

## Run from source

Install your distribution's Python 3, GTK 4, PyGObject, Pycairo with its PyGObject Cairo bindings, and libusb 1.0 runtime. Use the system Python if PyGObject came from your distribution. The profile and device CLI commands need Python and libusb. Vibration tests, paddle detection, and gyro mouse need the distribution's Python evdev package. Paddle detection and gyro mouse also need desktop-user access to `/dev/uinput`.

From this directory:

```sh
/usr/bin/python3 -m flydigi_linux demo
/usr/bin/python3 -m flydigi_linux
```

If the controller appears but its USB node is inaccessible, install the rule once and reconnect the receiver or USB cable.

```sh
sudo install -m 644 udev/70-direwolf-station.rules /etc/udev/rules.d/70-direwolf-station.rules
sudo udevadm control --reload-rules
```

The app runs as the desktop user. Loading and saving profiles briefly claim the controller's USB interface, which can interrupt an active game. The normal Linux input path uses `xpad`. Paddle detection and gyro mouse temporarily replace that gamepad with a virtual one.

## Profiles and diagnostics

Select a slot from the overview or use **Load selected slot** to load its full profile into every editor. Edits become a draft as you change the controls. The controller diagram in **Buttons** shows your draft mappings on the physical buttons. Hover over one to see its original button and full assignment. Click **Save to controller** or press **Ctrl+S** to save the loaded slot. The save bar names the target slot and reports progress through backup, transfer, and readback. Loading another slot or closing the app offers to save or discard the draft.

A save compares the onboard bytes against the loaded copy, backs up the original, and verifies the new revision and contents after reloading the slot. If the receiver disconnects during the save, the app reopens the same controller and checks the result before reporting success. **Make slot active** controls which profile the pad uses. Temporary reads and saves restore the previously active slot. Backups are under `${XDG_STATE_HOME:-~/.local/state}/direwolf-station/backups/`. Use **Restore from backup** in the header menu to load a backup into the draft, then save it to the selected slot. Use the **Manage backups** button in the header to review and delete individual backups.

Each slot keeps its five newest unpinned backups. Saving a backup removes older unpinned backups for that slot. In **Manage backups**, choose **Pin** to keep a backup outside the limit. **Unpin** can immediately remove an older backup if the slot already has five newer unpinned backups.

Enable **Device → Fast Swap Config** to switch directly on the Direwolf 4, even with the app closed. Hold **Fn** and press **A** for slot 1, **B** for slot 2, **X** for slot 3, or **Y** for slot 4. Flydigi ships this shortcut off by default. Each slot stores its own profile. After switching on the controller, use **Read active slot** in Overview to update the active marker while keeping your current draft open. [Direwolf 4 user manual](https://gamepadla.com/upload/manuals/flydigi-direwolf-4.pdf)

### Switch profiles

Connect in USB XInput over a data cable or the 2.4 GHz receiver. Under **Overview → Switch profiles**, load a slot, edit it with the profile controls, and select **Save to controller**. The app backs up and verifies the Switch slot separately from the PC bank. To use it, move the rear switch to **NS**, reconnect, and use the controller's profile shortcut if Fast Swap Config is enabled. Regular Bluetooth **BT** mode uses the PC bank. Bluetooth Switch mode in Flydigi-Linux provides input and motion monitoring.

**Restore defaults** stages factory defaults for the entire loaded profile, including button assignments, stick and trigger settings, gyro, vibration, and macros. It keeps the slot's saved name. Click **Save to controller** to apply the full profile with the normal backup and verification. **Revert draft** returns to the last saved version. Defaults are available for the FP4 variants covered by the Space Station 4.2.0.9 presets (132, 146, 147, 148).

| Area | Implemented | Verification |
| --- | --- | --- |
| USB device identity | Model, firmware, estimated battery percentage and charging state, USB or receiver connection | Verified over cable and receiver |
| PC profiles | Four independent slots, Fn + A/B/X/Y shortcut toggle, activate, edit name, export/import raw v3.1 profile, automatic backup and verified save | Shortcut setting and physical Fn + A/B/X/Y switching verified. A slot 3 save left the other three slots byte-for-byte intact |
| Switch profiles | Four separate slots, edit over XInput, import/export, separate backups and verified save | A Switch slot 4 edit was read back on model 132, firmware 7.2.4.0, and the original Switch and PC profiles were verified after restoring |
| Buttons | Gamepad remap and adjustable Turbo from 1 to 30 presses per second | All 18 hotspots exercised in GTK. All 30 rate settings acknowledged in device RAM |
| Sticks | Draggable response graphs, inner/outer dead zones, presets, rectangular/circular output | Independent tests observed Circular over USB and 2.4 GHz. Bluetooth Xbox and Switch may ignore the saved shape. [Direwolf 4 stick measurements](https://zamhomegamepad.blogspot.com/p/flydigi-direwolf-4.html) |
| Triggers | Dead zone and full-output percentages, with an optional draggable response curve | Graph changes tested in GTK. Physical response needs guided testing |
| Gyro | Onboard stick mapping and XInput gyro-to-mouse, activation, sensitivity and draggable response curve | Mouse movement and simultaneous virtual Xbox-style gamepad verified on receiver at the 1000 Hz setting |
| Macros | Timed button/stick sequences, play once/hold/toggle and repeat delay | v3.1 codec exercised in tests. Direwolf 4 playback needs guided testing |
| Vibration | Left/right grip strength, short tests, and independent continuous tests | Linux force feedback; motor response needs guided testing |
| Device | Standby timer, 500/1000 Hz polling rate, physical Turbo shortcut, Dock Smart Sleep, joystick debounce, automatic calibration, and rebounce | Settings changed, read back, and restored on a Direwolf 4. Dock behavior requires a compatible dock |
| Input test | Live stick plots, pressed-button indicators, USB report rate tests, Bluetooth Switch motion readings, and Bluetooth Xbox triggers and rumble test | USB sample measured approximately 961 reports/s over the receiver. SDL found both motion sensors in Switch mode and Linux accepted a rumble pulse in Xbox mode |

### Controller-wide settings

The **Device** page edits controller-wide settings. Settings are grouped into **Connection** for USB polling rate, **Power** for standby and Dock Smart Sleep, **Shortcuts** for Fast Swap Config and the physical Turbo button, and **Joystick processing** for debounce, rebounce, and automatic calibration. Apply changes on the Device page. The profile editor tabs use the loaded slot, and **Save to controller** writes that slot’s settings.

- **Turbo Function** in **Device** enables the physical shortcut. Hold **Turbo** and tap a supported button, then hold that button by itself for rapid fire. Repeat the shortcut to remove rapid fire from that button. With **Turbo Function** off, the shortcut does not assign rapid fire. Use **Buttons** to edit a profile’s per-button Turbo assignments and rates. The physical shortcut was tested with the app closed in both switch states. [Direwolf 4 user manual](https://gamepadla.com/upload/manuals/flydigi-direwolf-4.pdf)
- **Joystick debounce**, **Rebounce algorithm**, and **Automatic calibration** are controller-wide settings. Over the 2.4 GHz receiver, debounce reduced resting noise and calibration centered drifting axes after roughly three seconds with debounce enabled. In Switch mode, Rebounce reduced reverse input after release, while the resting Y offset persisted with calibration enabled and disabled. Bluetooth Xbox had less resting jitter and snapback with all three settings enabled, though the comparison changed them together. Flydigi documents that stick-center compensation can prevent calibration. [Hardware test notes](../RESEARCH.md#bluetooth-input-reports) · [Flydigi joystick settings guide](https://help.flydigi.com/docs/upa609to06zuigcg)
- **Dock Smart Sleep** is for a compatible charging dock. The controller accepted and reported the setting. Physical sleep and wake have yet to be tested.

Windows feature parity is incomplete. Outstanding work includes keyboard and mouse button remapping, macro recording from live inputs, guided stick/trigger/gyro calibration, raw motion telemetry in XInput, additional report-rate options, stick precision and center sensitivity, and vendor sharing.

## Gyro mouse while playing

Leave the controller in XInput. Load the active slot, choose **Gyro → Mouse**, set its activation and sensitivity, and save. In **Gyro**, click **Start gyro mouse** before starting the game. Your configured activation button controls mouse aiming. The controller stays in XInput while Linux exposes an Xbox-style gamepad and a separate relative mouse. The app shows incoming reports and mouse updates per second. Stop gyro mouse before editing a profile or changing the polling rate.

The current receiver was tested at its 1000 Hz setting. The mapper uses elapsed time to keep motion gain consistent across polling rates. Games need to accept simultaneous mouse and gamepad input. Closing the app or stopping gyro mouse releases the virtual devices and returns the controller to `xpad`.

Run just the mouse and gamepad bridge from a terminal with `/usr/bin/python3 -m flydigi_linux gyro-mouse`. Use **Ctrl+C** to stop it.

## Editors and input diagnostics

Open **Guide** in the app for connection steps and controller shortcuts. To test Bluetooth Switch mode, unplug the USB cable or receiver, set the controller to **NS**, and pair it through Linux Bluetooth. If it does not appear, hold **Fn + Home** for five seconds until the light flashes rapidly. Home is the Flydigi logo. In the app, click **Refresh devices**, select **Bluetooth Switch**, and open **Input test**. Switch mode reports the triggers as pressed or released. Move the controller to see the gyro in degrees per second and the accelerometer in g. The app smooths the displayed readings to make resting jitter less visible. [Flydigi pairing guide](https://flydigi.info/flydigi-direwolf-4/)

For regular Bluetooth, set the controller to **BT** and select XInput with **Fn + D-pad Right**. Pair **Xbox Wireless Controller** in Linux, then select **Bluetooth Xbox** in the app. **Input test** shows buttons, sticks and triggers, and offers a short vibration test. Native motion is available in Switch mode. Edit profiles and device settings through USB XInput or the 2.4 GHz receiver. [Flydigi mode guide](https://flydigi.info/flydigi-direwolf-4/)

On the **Buttons** page, hover over a hotspot on the Direwolf 4 drawing to see its assignment, then click to edit it. The rear view contains M1, M2, and the trigger hotspots. The dropdown also supports keyboard selection. The artwork follows the Appearance page of [Flydigi's Direwolf 4 manual](https://shops.flydigi.com/pages/flydigi-user-manual).

On **Sticks** and **Gyro**, drag the graph points to adjust the response. **Triggers** puts the dead zone and full-output point first. The dead zone sets how far you pull before output begins. The full-output point sets where the game starts receiving 100% trigger pressure. Open **Advanced response curve** to adjust the response between those limits. A straight line gives proportional output.

**Input test** starts monitoring when you open it and shows live presses, stick positions, and trigger travel. Select **Detect M1/M2** in **Input test** or **Buttons** to opt into separate rear-button highlights. The regular Linux driver reports the paddles' mapped outputs. Individual detection briefly reconnects the controller as a virtual XInput gamepad and needs desktop-user access to `/dev/uinput`. Use **Stop M1/M2 detection** to return to the regular driver and keep monitoring mapped inputs. Detection also stops when you leave both pages. Gyro mouse detects the paddles too, and Input test displays the measured USB rate in either session.

The sidebar shows battery levels in five bars over USB or the 2.4 GHz receiver. During our wired test, the reading stayed at **Charging (4/5 bars)** for about 75 minutes before the light turned green. Use the battery refresh button to take a fresh reading. If that read fails, the sidebar clears the previous value and the footer shows the error.

- **Full (100%)** appears when the controller reports level 5 with charging off, sends an explicit full-charge status, or reports four bars with charging off over USB. That wired four-bar reading matched the steady green light in our tests. The `probe` command shows the raw `battery` code and the reported bar count in `battery_level`. It sets `battery_likely_full` when it infers a full charge from the wired reading.
- **Low (1/5 bars)** and **Critical (0/5 bars)** appear in red. We observed the light flashing red at zero bars over the 2.4 GHz receiver. The point where it first starts flashing remains unmeasured. The light stays red when charging with the controller powered off. [Direwolf 4 user manual](https://ae01.alicdn.com/kf/S1a6aeadc81c54d4e95f476adfb06a80fu.pdf)

The configured polling rate is read when the controller is selected or refreshed. It appears in the sidebar, **Device**, and **Input test**, where the measured reports per second are shown separately. Change the configured rate in **Device** with **Set polling rate**. Open **Vibration** inside **Input test** to edit the loaded slot's vibration settings or run short and continuous tests without reconnecting the gamepad. Switch either motor on individually or use **Both motors**. The continuous test uses the draft strengths, defaults to 50% per motor when no slot is loaded, and stops when you leave the page.
