"""Generate local, self-contained reports without a server or external AI."""
from collections import defaultdict
from datetime import datetime
from html import escape

from .store import data_dir, iter_rows_for_day


def duration(seconds):
    minutes = int(seconds / 60)
    return f"{minutes // 60}h {minutes % 60:02d}m" if minutes >= 60 else f"{minutes}m {int(seconds) % 60:02d}s"


def summarize(rows):
    totals = defaultdict(float)
    topics = defaultdict(float)
    hours = defaultdict(float)
    inactive = 0
    switches = 0
    previous = None
    longest = 0
    run = 0
    for category, topic, start, end, idle in rows:
        seconds = end - start
        totals[category] += seconds
        topics[(category, topic)] += seconds
        inactive += seconds if idle else 0
        contiguous = previous and abs(start - previous[2]) < 2
        if contiguous and previous[0] != category and "Private" not in (previous[0], category):
            switches += 1
        if category in ("Study", "Development") and not idle:
            run = run + seconds if contiguous and previous[0:2] == (category, topic) else seconds
            longest = max(longest, run)
            cursor = start
            while cursor < end:
                boundary = min(end, cursor + 3600 - cursor % 3600)
                # Local hour offsets can include half-hours, so use local minute boundary instead.
                now = datetime.fromtimestamp(cursor)
                boundary = min(end, cursor + 3600 - now.minute * 60 - now.second - now.microsecond / 1e6)
                if boundary <= cursor:
                    break
                hours[now.hour] += boundary - cursor
                cursor = boundary
        else:
            run = 0
        previous = (category, topic, end)
    return totals, topics, hours, inactive, switches, longest


def generate(db, day):
    totals, topics, hours, inactive, switches, longest = summarize(iter_rows_for_day(db, day))
    total = sum(totals.values())
    productive = totals["Study"] + totals["Development"]
    known = total - totals["Unclassified"]
    coverage = known / total if total else 0
    adequate = total >= 3600 and coverage >= 0.8
    share = f"{productive / known * 100:.0f}%" if adequate and known else "Not enough data"
    advice = []
    if not total:
        advice.append("No observations yet. Start an authorized capture session.")
    elif not adequate:
        advice.append("Not enough reliable classified activity for personal productivity recommendations. At least one hour of observations and 80% classification coverage are required.")
        if coverage < 0.8:
            advice.append("Review unclassified activity and try KDE window context (--window-context) to improve coverage.")
    else:
        if totals["Entertainment"] >= 1800:
            advice.append("Try limiting entertainment to one planned break tomorrow.")
        if switches >= 12:
            advice.append("Group related tasks into uninterrupted blocks and reduce category switching.")
        if totals["Unclassified"] > total * 0.2:
            advice.append("A substantial portion is unclassified; improve the topic rules before interpreting totals.")
        if totals["Study"] < 3600:
            advice.append("If study is a priority, reserve a dedicated study block tomorrow.")
        if len(hours) >= 3 and productive >= 3600:
            advice.append(f"The largest observed productive hour began at {max(hours, key=hours.get):02d}:00. Compare this with other days before drawing a conclusion about your best focus period.")
        if not advice:
            advice.append("Repeat the routines that supported today's observed study and development.")
    def bars(items):
        return "".join(f'<div class="line"><span>{escape(str(label))}</span><b>{duration(sec)}</b></div>'
                       f'<progress max="{max(total, 1):.3f}" value="{sec:.3f}"></progress>'
                       for label, sec in items)
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>DayLens — {day}</title><style>
:root{{color-scheme:dark}}*{{box-sizing:border-box}}body{{font:16px system-ui;background:#10151d;color:#e9edf5;max-width:900px;margin:40px auto;padding:0 20px}}
h1{{font-size:34px;margin-bottom:4px}}small,p{{color:#aab7c8}}section{{background:#19222e;border:1px solid #2b394a;border-radius:14px;padding:22px;margin:18px 0}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px}}.metric{{background:#202c3b;padding:14px;border-radius:10px}}.metric b{{display:block;font-size:24px;margin-top:8px}}
.line{{display:flex;justify-content:space-between;gap:12px;margin-top:15px}}progress{{width:100%;height:9px;accent-color:#62c4a3}}li{{margin:10px 0}}h2{{font-size:19px}}
</style><h1>DayLens</h1><p>Daily review · {day} · local report</p>
<section class="grid"><div class="metric">Observed time<b>{duration(total)}</b></div><div class="metric">Study<b>{duration(totals["Study"])}</b></div><div class="metric">Development<b>{duration(totals["Development"])}</b></div><div class="metric">Classification coverage<b>{coverage * 100:.0f}%</b></div><div class="metric">Study + development share of classified time<b>{share}</b></div></section>
<p>Unclassified time is unknown, not wasted. Labels are estimates of visible activity, not a measure of your worth or effort.</p>
<section><h2>Activity distribution</h2>{bars(sorted(totals.items(), key=lambda x:-x[1]))}</section>
<section><h2>Topics observed</h2>{bars([(f"{cat} · {topic}",sec) for (cat,topic),sec in sorted(topics.items(),key=lambda x:-x[1])])}</section>
<section><h2>Focus indicators</h2><p>Observed category changes: {switches} · Longest observed study/development topic: {duration(longest)} · No-input time: {duration(inactive)}</p><p>No-input time is only measured where the desktop supports it (currently GNOME, not KDE Wayland). Zero flagged time does not prove continuous activity; lectures and reading may need no input.</p></section>
<section><h2>Tomorrow's suggestions</h2><ul>{''.join('<li>'+escape(item)+'</li>' for item in advice)}</ul></section>
<p>Heuristic estimates, not verified accomplishments. Unobserved gaps, lock time and paused capture are excluded. Classification can be wrong; no camera, keystrokes or raw screenshot history is collected.</p></html>"""
    directory = data_dir() / "reports"
    directory.mkdir(mode=0o700, exist_ok=True)
    target = directory / f"{day}.html"
    temp = target.with_suffix(".tmp")
    temp.write_text(html, encoding="utf-8")
    temp.replace(target)
    return target
