# Flipper One support (experimental)

Phantom Sec has a separate ARM64 terminal package intended for Flipper One's Linux environment.

## What this means

- The package is built for 64-bit ARM Linux (AArch64).
- It launches Phantom Sec's terminal menu, not the desktop GUI.
- The installer places one application file in `~/.local/bin`; it does not need root access.
- It does not modify system settings, firmware, boot files, or device profiles.
- It does not integrate with FlipCTL's App Manager or provide direct access to device-specific hardware.

Flipper One and Flipper OS are under active development. Flipper OS is described by its developers as a Debian-based Linux environment, and the Flipper One hardware platform uses the RK3576 family. This package is therefore an architecture-and-userspace compatibility target, not an official Flipper Devices app or certification.

## Install

1. Download `Phantom-Sec-Flipper-One-arm64.tar.gz` from the official Phantom Sec GitHub Release.
2. Extract the archive into a folder.
3. Open a terminal in that extracted folder.
4. Run:

   ```sh
   sh install.sh
   ```

5. Start Phantom Sec with:

   ```sh
   phantom-sec
   ```

If `~/.local/bin` is not on your PATH, use `~/.local/bin/phantom-sec`.

## Compatibility notes

- Requires a 64-bit ARM userspace.
- Uses the terminal menu and does not require a graphical desktop.
- The build is produced on an ARM64 Linux runner. Physical testing on retail Flipper One hardware is not claimed until such hardware and a supported Flipper OS release are available.
- Use Phantom Sec only for defensive checks on devices and networks you own or are explicitly authorized to assess.

See the [official Flipper One developer portal](https://docs.flipper.net/one) and [Flipper OS overview](https://blog.flipper.net/flipper-os-the-operating-system-for-flipper-one/) for current platform information.
