import argparse
from datetime import date, datetime, timedelta
import fcntl
from io import BytesIO
import os
import shutil
import subprocess
import time
import webbrowser

from .classify import classify
from .report import generate
from .store import add, connect, data_dir


def ocr(frame):
    # Tesseract is transient; limit OpenMP threads to avoid competing with foreground work.
    env = dict(os.environ, OMP_THREAD_LIMIT="1", OMP_NUM_THREADS="1")
    result = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "11"],
                            input=frame, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            timeout=4, check=True, env=env)
    return result.stdout.decode("utf-8", errors="replace")


def watch(args):
    from PIL import Image, ImageChops, ImageStat
    from .capture import Capture
    if not shutil.which("tesseract"):
        raise RuntimeError("Install tesseract before starting.")
    if os.environ.get("XDG_SESSION_TYPE") != "wayland":
        raise RuntimeError("DayLens requires a KDE or GNOME Wayland session.")
    root = data_dir()
    lock = (root / "watch.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise RuntimeError("DayLens is already running.")
    db = connect()
    # Lower priority for CPU contention, without reserving any CPU time.
    try:
        os.nice(max(0, 10 - os.nice(0)))
    except OSError:
        pass
    cap = Capture(width=args.width)
    day = date.today()
    last_report = 0
    previous = None
    thumbnail = None
    activity = None
    last_ocr = 0
    fresh = True
    samples = 0
    missing = 0
    context = None
    last_context = ('', '')
    try:
        print("Select your own monitor in the system screen-sharing dialog. Stop with Ctrl+C or the desktop sharing indicator.", flush=True)
        cap.start()
        if args.window_context and cap.is_kde:
            from .window_context import WindowContext
            try:
                context = WindowContext(cap.bus)
                context.start()
                print("Temporary KDE window context enabled; titles are not saved.", flush=True)
            except Exception as error:
                if context is not None:
                    context.close()
                    context = None
                print(f"Window context unavailable ({type(error).__name__}); using OCR only.", flush=True)
        if cap.is_kde:
            print("KDE Wayland detected. Idle-input metrics are not available yet.", flush=True)
        print("DayLens recording: local-only; raw screenshots and OCR text are not saved.", flush=True)
        if (root / "paused").exists():
            print("Paused marker exists. Use python3 -m daylens resume to resume analysis.", flush=True)
        generate(db, day - timedelta(days=1))
        deadline = time.monotonic()
        while True:
            cap.pump()
            current_day = date.today()
            if current_day != day:
                generate(db, day)
                day = current_day
                last_report = 0
            if time.monotonic() - last_report >= 300:
                generate(db, day)
                last_report = time.monotonic()
            if (root / "paused").exists() or cap.locked():
                previous = thumbnail = activity = None
                fresh = True
                missing = 0
            else:
                frame = cap.sample(fresh=fresh)
                fresh = False
                if frame is None:
                    missing += 1
                    if missing == 3:
                        print("No new frames received for three samples. Try changing the visible screen.", flush=True)
                else:
                    missing = 0
                    samples += 1
                    if samples == 1:
                        print("First screen frame received successfully.", flush=True)
                    if args.verbose:
                        width, height = cap.output_size
                        print(f"Frame {samples}: {width}x{height}, {len(frame) // 1024} KiB JPEG buffer", flush=True)
                wall = time.time()
                mono = time.monotonic()
                if frame is None or cap.locked() or (root / "paused").exists():
                    previous = thumbnail = activity = None
                    if frame is not None:
                        fresh = True
                else:
                    idle = cap.idle_seconds()
                    with Image.open(BytesIO(frame)) as image:
                        if image.size != cap.output_size:
                            raise RuntimeError(f"Decoded JPEG size {image.size} differs from negotiated size {cap.output_size}.")
                        small = image.resize((128, 72)).convert("L")
                    current_context = context.value if context is not None else ("", "")
                    changed = current_context != last_context or thumbnail is None or ImageStat.Stat(ImageChops.difference(small, thumbnail)).mean[0] > 1.5
                    if changed or activity is None or mono - last_ocr >= 60:
                        try:
                            activity = classify(ocr(frame), *current_context)
                            cap.pump()
                            if context is not None and context.value != current_context:
                                activity = None  # Window changed during OCR; do not mix evidence.
                            last_context = current_context
                            thumbnail = small
                            if args.verbose:
                                print("Classification:", activity.category + " / " + activity.topic if activity else "Window changed; sample skipped", flush=True)
                            last_ocr = mono
                        except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
                            activity = None
                            thumbnail = None
                    if cap.locked() or (root / "paused").exists():
                        previous = thumbnail = activity = None
                        fresh = True
                    elif activity is None or activity.category == "Private":
                        previous = None
                    else:
                        # Credit only bounded adjacent observations, never downtime.
                        if previous:
                            start, old_mono, old_activity, old_idle = previous
                            elapsed = mono - old_mono
                            if 0 < elapsed <= args.interval * 2 and 0 < wall - start <= args.interval * 2:
                                add(db, start, wall, old_activity, old_idle)
                        previous = (wall, mono, activity, idle is not None and idle >= 300)
                    del frame
            deadline += args.interval
            while time.monotonic() < deadline:
                cap.pump()
                time.sleep(min(0.5, max(0, deadline - time.monotonic())))
            if time.monotonic() - deadline > args.interval:
                deadline = time.monotonic()
    finally:
        if context is not None:
            context.close()
        cap.close()
        generate(db, date.today())
        db.close()
        lock.close()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="DayLens personal screen watcher")
    sub = parser.add_subparsers(dest="command", required=True)
    capture = sub.add_parser("watch", help="Request screen-sharing permission and start tracking")
    capture.add_argument("--interval", type=float, default=5)
    capture.add_argument("--width", type=int, default=1280, choices=(960, 1280, 1440, 1920),
                         help="Capture width in pixels; lower saves memory but may reduce OCR accuracy")
    capture.add_argument("--window-context", action="store_true", help="Opt in to temporary KDE active-window and title context in RAM")
    capture.add_argument("--verbose", action="store_true", help="Log frame counts and sizes, never screen contents")
    report = sub.add_parser("report", help="Build a local HTML daily report")
    report.add_argument("--date", type=date.fromisoformat, default=date.today())
    report.add_argument("--open", action="store_true")
    sub.add_parser("pause", help="Pause analysis; desktop sharing remains active")
    sub.add_parser("resume", help="Resume analysis in the authorized session")
    args = parser.parse_args()
    try:
        if args.command == "watch":
            if not 2 <= args.interval <= 60:
                parser.error("Interval must be between 2 and 60 seconds.")
            watch(args)
        elif args.command == "report":
            with connect() as db:
                path = generate(db, args.date)
            print(path)
            if args.open:
                webbrowser.open(path.as_uri())
        elif args.command == "pause":
            (data_dir() / "paused").touch(mode=0o600)
            print("Analysis paused. To stop sharing entirely, stop the capture session.")
        elif args.command == "resume":
            (data_dir() / "paused").unlink(missing_ok=True)
            print("Analysis resumed if a capture session is running.")
    except KeyboardInterrupt:
        print("\nDayLens stopped.")
    except (RuntimeError, ImportError, OSError) as error:
        parser.exit(1, f"DayLens: {error}\n")


if __name__ == "__main__":
    main()
