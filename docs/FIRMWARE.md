# Direwolf 4 firmware updates and recovery

**An interrupted firmware update can leave the controller unresponsive. Automatic firmware rollback is unavailable after the new firmware commits.**

## Before installing

- Use a USB data cable connected directly to the computer. Flydigi-Linux only installs controller firmware over wired USB in XInput mode. Disconnect the 2.4 GHz receiver to avoid selecting it by mistake.
- Charge the controller to at least 40% as reported by Flydigi-Linux. Keep the computer on stable power and prevent it from sleeping during the update.
- Save any open profile edits and stop gyro mouse. Update the USB permissions rule if the AppImage or portable build cannot access the controller. [USB permissions setup](USER-GUIDE.md#usb-permissions-for-portable-builds)
- Keep the USB cable connected, leave the controller powered, and keep Flydigi-Linux open until it verifies the firmware after the controller reboots. [Flydigi update guidance](https://flydigiglobal.helplook.com/docs/Updates-Maintenance)

## Check and install

Open **Check for firmware updates** in **Overview** or **Device**. The app queries Flydigi using the controller’s model and installed firmware. You can check over the 2.4 GHz receiver, then switch to wired USB to install. Linux installation currently supports **Direwolf 4 model 132, version 7.2.3.9 → 7.2.4.0**. Other firmware offers require a verified installation path.

Before entering update mode, the app verifies the official image against its known SHA-256 checksum and backs up the four PC profiles. Export any Switch profiles you want to keep before updating. During transfer, it checks each acknowledgment and stops on a missing acknowledgment or device error. After the update, it verifies the version reported over XInput. The app reports success only after reading back the target version.

## Recover after an interruption

If the transfer fails, give Flydigi-Linux time to return the controller to XInput and check the version. If recovery is pending, reconnect the same controller to the same USB port. Open Flydigi-Linux and choose **Recover USB mode** in **Overview** or **Device**.

Recovery returns a responsive controller to XInput and reports which firmware boots.

- **7.2.3.9** — The previous firmware is working. You can keep using it or choose **Check for firmware updates** to retry.
- **7.2.4.0** — The update took effect. You can resume using the controller.
- **Still unresponsive over USB** — Follow Flydigi’s recovery guidance. [Flydigi update guidance](https://flydigiglobal.helplook.com/docs/Updates-Maintenance)

Flydigi-Linux can read the installed firmware version and back up profiles. Reading back the firmware image and downgrading remain unverified. [Hardware research](../RESEARCH.md)

If a profile needs to be recovered, use **Restore from backup** to load it as a draft, then save it to its original slot. **Manage backups** lists the saved profile files.

## Use the packaged app from a terminal

For a Debian, Ubuntu, or Fedora package, use the installed launcher.

```sh
flydigi-linux firmware check
flydigi-linux firmware install --yes
flydigi-linux firmware recover
```

For an AppImage, run the downloaded file with the same arguments. For example, `./Flydigi-Linux-*.AppImage firmware check` works from a folder with one matching AppImage. For the portable archive, use `./AppRun firmware check` from the extracted folder.

If multiple USB ports have pending recovery, add `--port` and the port shown in the app, for example `flydigi-linux firmware recover --port 1-2`.
