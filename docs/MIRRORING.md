# Screen mirroring (AirPlay with UxPlay)

The iPhone sends its screen with AirPlay over Wi-Fi. [UxPlay](https://github.com/FDH2/UxPlay) is an open
source AirPlay receiver for Linux and Windows. iPhone Bridge starts it for you with low-delay settings:

```
uxplay -n "iPhone Bridge" -nh -fps 60 -vsync no
```

On the iPhone: **Control Center → Screen Mirroring → iPhone Bridge**. Rotate the phone and the window follows.

## Install on Linux (Debian, Ubuntu, Kali)

```sh
sudo apt install uxplay
```

UxPlay needs the laptop's firewall to allow it on the local network. With `-p` ("Fixed network ports" in
the app) it uses TCP 7100, 7000, 7001 and UDP 6000, 6001, 7011, which are easy to allow.

## Install on Windows

UxPlay is built with MSYS2 on Windows. Follow the section **"Building UxPlay on Microsoft Windows, using
MSYS2 with the MinGW-64 compiler"** in the UxPlay README. In short:

1. Install MSYS2, open the **UCRT64** terminal, run `pacman -Syu`.
2. Install the build tools and GStreamer packages the README lists (`mingw-w64-ucrt-x86_64-cmake`,
   `-gcc`, `-libplist`, `-gstreamer`, `-gst-plugins-base` and the other plugin packages).
3. Clone UxPlay, build with CMake, and copy `uxplay.exe` somewhere you keep programs.
4. In iPhone Bridge → **Screen mirror**, set the path to `uxplay.exe` (it is found automatically in
   `C:\msys64\ucrt64\bin`).
5. Allow `uxplay.exe` through the Windows firewall on **private** networks when Windows asks.

UxPlay 1.74 and newer can run with its own built-in mDNS, so the Bonjour SDK is usually not needed (see its README).

## Tips

- Same Wi-Fi for phone and laptop. A 5 GHz network gives less delay. The laptop can also join the
  iPhone's Personal Hotspot.
- Lower the delay further: keep "Lowest delay" on, close other video apps, and use a wired network on
  the laptop side if the router is close.
- iOS doesn't mirror DRM-protected video or the passcode screen, and mirroring stops when the phone locks.
- Any other AirPlay receiver also works; iPhone Bridge only needs the keyboard/mouse part then.

## Why not over USB?

Apple's USB screen capture is only available to macOS (QuickTime). There is no supported way to get the
iPhone screen over USB on Windows or Linux, so the mirror uses Wi-Fi.
