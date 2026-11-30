# DayLens — personal screen watcher

Fedora KDE Plasma/Wayland first; GNOME also supported by design. This is a first MVP, not a finished AI coach. No cloud, accounts, raw screenshot archive, or API keys.

## Install on Fedora

```sh
sudo dnf install python3 python3-gobject python3-dbus python3-pillow gstreamer1 gstreamer1-plugins-base gstreamer1-plugins-good pipewire-gstreamer tesseract tesseract-langpack-eng xdg-desktop-portal xdg-desktop-portal-kde
```

Use Fedora's system Python (not a default isolated virtual environment), because the GI and D-Bus bindings are installed by DNF. Run as your normal desktop user, never root.

```sh
echo "$XDG_SESSION_TYPE"
echo "$XDG_CURRENT_DESKTOP"
gst-inspect-1.0 pipewiresrc
python3 -m unittest discover -s tests -v
python3 -m daylens watch
```

Choose the monitor you personally use in KDE's screen-share dialog. GNOME users should install xdg-desktop-portal-gnome instead of the KDE backend. The portal's recording indicator remains visible. No permission bypass or unattended login startup. A new session may require permission again. Stop with Ctrl+C or the desktop's stop-sharing control.

In a second terminal in this repository:

```sh
python3 -m daylens report --open
python3 -m daylens report --date 2026-11-30 --open
python3 -m daylens pause
python3 -m daylens resume
```

Pause stops OCR and activity logging, not the authorized video stream itself; stop sharing for a complete capture stop. The pause flag persists between runs.

## Low-resource mode (recommended)

The default fits the portal-reported aspect ratio into an explicitly bounded 1280-pixel maximum dimension (16:9 fallback), uses grayscale JPEG, and converts only one frame on demand per sampling attempt. Both dimensions are fixed to avoid scaler overflow. Grayscale thumbnails, a bounded capture pipeline, a single OCR subprocess with one OpenMP thread, lower CPU scheduling priority, compact SQLite intervals and streaming report aggregation. No LLM, browser server or GUI process stays resident. Capture still uses the authorized desktop video stream, so KWin/GNOME and PipeWire overhead is additional.

For an optional memory guard on Fedora with systemd user scopes:

```sh
systemd-run --user --scope --unit=daylens-watch \
  -p MemoryAccounting=yes -p MemoryHigh=200M -p MemoryMax=350M \
  -p CPUWeight=20 \
  python3 -m daylens watch
```

The soft limit can slow processing under pressure; the hard limit may kill the watcher or its OCR subprocess if exceeded. These are initial guardrails, not measured usage or guaranteed safe limits. They apply to the watcher scope and descendants, not desktop compositor memory.

In another terminal while running:

```sh
systemctl --user show daylens-watch.scope -p MemoryCurrent -p MemoryPeak -p CPUUsageNSec
systemd-cgtop --user
```

For even smaller frames, use `python3 -m daylens watch --width 960` (may reduce text recognition). Larger widths are available if necessary. The sampling interval remains five seconds by default. `--verbose` reports the negotiated dimensions and JPEG buffer sizes. The compositor still streams frames; conversion is demand-gated. Static screens may not produce a fresh frame on some compositors. No resident AI model is planned; future AI summaries should run on demand and unload afterward.

## Optional KDE window context

```sh
python3 -m daylens watch --window-context --verbose
```

Explicitly opt in to foreground application class and window title context. A temporary KWin 6 script sends only active-window changes and caption changes to the existing watcher D-Bus connection. No separate daemon, browser extension, permanent KWin installation or raw title history. It is loaded after screen-sharing permission and normally unloaded on exit. On abnormal termination, log out to clear the temporary script. It falls back to OCR if initialization fails. Titles can contain sensitive text; stop sharing before private activity. This feature requires testing on your Plasma version. It does not provide exact URLs or prove what the user is doing. Verbose mode prints derived categories and topics only, not OCR or titles.

Reports now show classification coverage and withhold productivity recommendations when fewer than 60 minutes have been observed or coverage is below 80%. Existing rows are not reclassified because OCR text was never retained.

## Current pipeline

- Sample authorized PipeWire frames every five seconds by default, with a reduced-rate GStreamer pipeline. Single monitor.
- Compare grayscale thumbnails; OCR changed content and refresh at least once per minute when frames are available.
- Tesseract OCR in memory; keyword rules classify study topics, programming, entertainment or unknown. No OCR text, URLs, images or window titles are written to disk.
- KDE/GNOME lock-state checks fail closed. On KDE Wayland, input idle time is unavailable in this build; the report must not be interpreted as showing zero idle time. GNOME flags no-input time after five minutes. Sensitive OCR keywords cause samples to be discarded, but this is not a comprehensive privacy filter: stop sharing before banking, passwords or confidential work.
- SQLite records derived labels and bounded observed intervals; missing frames, sleep gaps, pauses and lock periods are not intentionally counted. Sampling is approximate.
- Local HTML report refreshes every five minutes, at midnight while running, and on exit. If not running at midnight, the next start also generates yesterday's report. No internet connection is needed after dependency installation.

Data lives under `~/.local/share/daylens/` (or XDG_DATA_HOME). Reports are in `reports/`. The data directory is restricted to your user; it is not encrypted. To delete all history, stop the watcher first, then remove this directory. Keep it outside this public Git repository.

## Limitations and next steps

The KDE/GNOME PipeWire capture path needs testing on your Fedora laptop. Use `python3 -m daylens watch --verbose` for frame counts and detailed GStreamer errors. No image or OCR content is logged. If the portal closes, restart manually. Some desktops may not expose the required lock-state API; this build intentionally refuses to analyze frames in that case. Static screens may yield no new frames on some compositors. One screen only. Heuristic classification can misinterpret visible text and cannot establish actual learning or attention.

Next: ActivityWatch/browser context, more reliable session aggregation, local Ollama classification and evidence-grounded daily summaries, interactive dashboard, and an opt-in user service after capture is validated. No distribution or multi-user work.
