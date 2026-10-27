# Testing bdrip on Windows through WSL2

bdrip is a Linux tool. You can test it on a Windows PC by forwarding the USB
Blu-ray drive into WSL2 with [usbipd-win](https://github.com/dorssel/usbipd-win).
This was used for the first real-drive test: a MATSHITA BD-CMB UJ141EL in a USB
enclosure (`13fd:0840`), WSL 3.0.3, kernel 6.18.54.1, Ubuntu with libbluray 1.4.1.

## One-time setup

1. Turn on CPU virtualization in the BIOS. On AMD it's called SVM. On ASUS
   boards it's under Advanced → CPU Configuration → SVM Mode.
2. In an admin PowerShell, run `wsl --install -d Ubuntu`, then reboot.
3. Run `winget install usbipd`.
4. Find the drive in `usbipd list`. Several devices may show as "USB Mass
   Storage Device". To find the drive's USB ID, look up the parent of the
   `USBSTOR\CDROM...` device in Device Manager or with
   `Get-PnpDeviceProperty -KeyName DEVPKEY_Device_Parent`.
5. In an admin PowerShell, run `usbipd bind --busid <id>`.
6. In Ubuntu, install the tools and bdrip:

   ```sh
   sudo apt install ffmpeg libbluray-bin libaacs0 libbdplus0 eject pipx
   pipx install --editable /mnt/<drive>/path/to/bdrip
   ```

The stock WSL2 kernel has everything bdrip needs: `CONFIG_BLK_DEV_SR=y`,
`CONFIG_CHR_DEV_SG=y` and `CONFIG_USB_STORAGE=m`. The default Ubuntu user is
already in the `cdrom` group.

## Each session

```powershell
usbipd attach --wsl --busid <id> --auto-attach    # leave this running
```

While the drive is attached, it disappears from Windows. To give it back, stop
the attach command and run `usbipd detach --busid <id>`.

## The spin-up reset problem

The test drive reset itself each time it spun up from idle, about 40 s after
the last read. Under Windows a reset like that goes unnoticed, but it breaks
the USB/IP connection. The kernel log shows `vhci_hcd: connection closed`,
then I/O errors on sector 64, and `/dev/sr0` disappears. libbluray then
reports `udfread ERROR: ECMA 167 Volume Recognition failed`, which looks like
an unreadable disc but isn't.

Two things work around it:

- `--auto-attach` reconnects the drive after each reset.
- [scripts/wsl-bdrip.sh](../scripts/wsl-bdrip.sh) retries a warm-up read
  until the drive answers. It then keeps the drive busy with a small read every
  10 s while bdrip runs:

  ```sh
  scripts/wsl-bdrip.sh scan
  scripts/wsl-bdrip.sh rip --name "Movie (2010)"
  ```

The reset may come from USB power: slim drives can draw more than one port
supplies when spinning up. If it also happens on native Linux, try another
port, the enclosure's Y-cable, or a powered hub.

**Don't let Windows sleep during a rip.** Sleep breaks the USB/IP connection
without `--auto-attach` noticing, and WSL keeps the old `/dev/sr0`. Any read of
it then hangs in the kernel, and even `kill -9` can't stop it. To recover, run
`wsl --shutdown`, then `usbipd attach --wsl --busid <id> --auto-attach` again.

The same steps work for the Docker image. Build it inside WSL, then run
`scripts/docker-bdrip.sh` there.

Throughput through USB/IP was about 5 MB/s, roughly 1× Blu-ray speed. Ripping
a feature takes well over an hour this way, so expect a native Linux machine
to be much faster.
