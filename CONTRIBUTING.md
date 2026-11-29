# Development

Run these from the repository root with the system Python.

```sh
/usr/bin/python3 -m flydigi_config demo
/usr/bin/python3 -m unittest discover -s tests -v
```

The demo lets you exercise profile editing without opening USB hardware. Unit tests cover profile encoding, protocol transactions, and motion decoding.

## Code layout

- `flydigi_config/` is the public launcher and holds the app name.
- `direwolf/usb.py` discovers the Direwolf 4 and handles USB access. `direwolf/protocol.py` reads device status and implements onboard profile transactions. `direwolf/profile.py` edits the Direwolf 4 profile format.
- `direwolf/gui.py`, `direwolf/widgets.py`, and `direwolf/controller_art.py` make up the GTK interface. `direwolf/input.py` handles Linux input and force feedback. `direwolf/gyro.py` relays raw input to a virtual gamepad and can drive a virtual mouse.

## Adding a controller

Record the model ID, firmware, USB identity, and connection mode you tested. Verify discovery and read-only identification before implementing writes. A shared profile format can help with field decoding, while USB commands, model-specific options, and save behavior still need independent verification.

When testing writes on hardware, start with a reversible change, compare a fresh readback, and confirm that the previous active slot is restored. Record the results in [RESEARCH.md](RESEARCH.md). Capture only the protocol bytes needed for a fixture and omit device-specific IDs or personal profile contents.
