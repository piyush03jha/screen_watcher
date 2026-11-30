# DayLens — personal screen watcher

Fedora GNOME/Wayland first. This is a first MVP, not a finished AI coach. No cloud, accounts, raw screenshot archive, or API keys.

## Install on Fedora

```sh
sudo dnf install python3 python3-gobject python3-dbus python3-pillow gstreamer1 gstreamer1-plugins-base gstreamer1-plugins-good pipewire-gstreamer tesseract tesseract-langpack-eng xdg-desktop-portal xdg-desktop-portal-gnome
```

Use Fedora's system Python (not a default isolated virtual environment), because the GI and D-Bus bindings are installed by DNF. Run as your normal desktop user, never root.

```sh
echo "$XDG_SESSION_TYPE"
echo "$XDG_CURRENT_DESKTOP"
gst-inspect-1.0 pipewiresrc
python3 -m unittest discover -s tests -v
python3 -m daylens watch
```

Choose the monitor you personally use in GNOME's screen-share dialog. The portal's recording indicator remains visible. No permission bypass or unattended login startup. A new session may require permission again. Stop with Ctrl+C or GNOME's stop-sharing control.

In a second terminal in this repository:

```sh
python3 -m daylens report --open
python3 -m daylens report --date 2026-11-30 --open
python3 -m daylens pause
python3 -m daylens resume
```

Pause stops OCR and activity logging, not the authorized video stream itself; stop sharing for a complete capture stop. The pause flag persists between runs.

## Current pipeline

- Sample authorized PipeWire frames every five seconds by default, with a reduced-rate GStreamer pipeline. Single monitor.
- Compare grayscale thumbnails; OCR changed content and refresh at least once per minute when frames are available.
- Tesseract OCR in memory; keyword rules classify study topics, programming, entertainment or unknown. No OCR text, URLs, images or window titles are written to disk.
- GNOME lock-state check fails closed. No-input time is flagged after five minutes, not assumed to be distraction. Sensitive OCR keywords cause samples to be discarded, but this is not a comprehensive privacy filter: stop sharing before banking, passwords or confidential work.
- SQLite records derived labels and bounded observed intervals; missing frames, sleep gaps, pauses and lock periods are not intentionally counted. Sampling is approximate.
- Local HTML report refreshes every minute, at midnight while running, and on exit. If not running at midnight, the next start also generates yesterday's report. No internet connection is needed after dependency installation.

Data lives under `~/.local/share/daylens/` (or XDG_DATA_HOME). Reports are in `reports/`. The data directory is restricted to your user; it is not encrypted. To delete all history, stop the watcher first, then remove this directory. Keep it outside this public Git repository.

## Limitations and next steps

The real GNOME/PipeWire capture path needs testing on your Fedora laptop. If the portal closes, restart manually. Some desktops may not expose the required lock-state API; this build intentionally refuses to analyze frames in that case. Static screens may yield no new frames on some compositors. One screen only. Heuristic classification can misinterpret visible text and cannot establish actual learning or attention.

Next: ActivityWatch/browser context, more reliable session aggregation, local Ollama classification and evidence-grounded daily summaries, interactive dashboard, and an opt-in user service after capture is validated. No distribution or multi-user work.
