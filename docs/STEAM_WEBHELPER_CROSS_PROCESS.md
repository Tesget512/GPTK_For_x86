# Steam WebHelper Cross-Process Presentation Resolution

Date: 2026-12-03

## Scope

This investigation validated Windows Steam in a disposable Port86-owned Wine
prefix with Gcenx Wine 11.21 and local D3DMetal-x86 v135. It did not touch
`/Applications/CrossOver.app`, a formal Steam bottle, `DailyApps`, or an
external Steam library. GravityMark and the blacklisted L2 tests were not run.

## Root Cause

Gcenx Wine 11.21's `winemac.so` contains:

```text
Cross-process child window Metal swapchains are not implemented
```

Steam CEF renders in `steamwebhelper_real.exe`, while its parent HWND belongs
to `steam.exe`. A GPU child process combined with Metal presentation therefore
crosses Wine's process-local window boundary.

## Verified Resolution

The working strategy keeps GPU handling in the CEF browser process and forces
software compositing:

```text
steam.exe:
  -cef-disable-gpu
  -cef-disable-gpu-compositing

steamwebhelper browser process:
  --in-process-gpu
  --disable-gpu
  --disable-gpu-compositing
```

These switches are applied together. The first prevents a separate browser GPU
process from stalling in the known partial mode; the latter two avoid the
cross-process Metal swapchain path.

## Live Evidence

The isolated validation produced:

- No `steamwebhelper_real.exe --type=gpu-process` process.
- A live `--type=renderer` process.
- Browser CPU fell from a short startup peak of about `27.9%` to about `1%`
  rather than remaining pinned at 100%.
- Zero matches for
  `Cross-process child window Metal swapchains are not implemented` under
  `WINEDEBUG=+macdrv`.
- Steam created the expected `705x440` `Sign in to Steam` window.
- `webhelper.txt` reported `WaitingForCredentials`, and `webhelper_js.txt`
  reported a connected transport and completed login UI stores.
- User-visible screenshot confirmation showed the complete Steam login screen,
  including account/password fields, QR code, and help links.

The confirmed screenshot has `1,240,800` non-black pixels
(`non_black_fraction=1.0`) and `1,108` unique colors.

## Capture Limitation

Win32 `PrintWindow` returned a successful call but an all-zero surface for both
flag 0 and `PW_RENDERFULLCONTENT` (`0x2`). macOS `screencapture` and
`CGWindowListCreateImage` were blocked by the host's Screen Recording
permission. The visual conclusion therefore uses the user-confirmed on-screen
image, consistent with the independent process and `+macdrv` evidence.

## Result

The combined CEF mode is the default Port86 Steam rendering policy. The old
single-switch modes remain explicit compatibility options. `Steam.cfg` update
pausing and wrapper repair behavior remain part of the managed lifecycle.
