"""Local heuristic classification; OCR text is never persisted."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Activity:
    category: str
    topic: str
    confidence: str = "low"


TOPICS = {
    "Control systems": r"control systems?|transfer function|root locus|routh.hurwitz|bode plot",
    "Probability": r"probability|bayes|random variable|sample space",
    "Engineering mathematics": r"engineering mathematics|integration|differentiation|linear algebra|eigenvalue|laplace transform",
    "GATE preparation": r"\bgate\b.{0,35}(exam|lecture|202[0-9]|syllabus|preparation|pyq)|gate wallah|gate academy|previous year question",
    "Quantum physics": r"quantum|schr.dinger|wave function|photoelectric",
}


def classify(text: str, app: str = "", title: str = "") -> Activity:
    # Normalize OCR whitespace, but retain the more reliable foreground identity.
    text = " ".join(text.lower().split())
    app = app.lower()
    title = " ".join(title.lower().split())
    text = title + " " + text
    def has(pattern):
        return bool(re.search(pattern, text))
    # Conservative suppression: avoid storing any activity for sensitive screens.
    if has(r"password manager|keepass|bitwarden|one.time password|\botp\b|internet banking|private browsing|incognito|recovery phrase|enter your password"):
        return Activity("Private", "Excluded", "high")
    if has(r"daylens.{0,40}(daily review|local report)|observed time.{0,100}productive share"):
        return Activity("Other", "Productivity review", "medium")
    # A real IDE identity is stronger evidence than incidental academic words.
    if re.search(r"(^|[. /-])(code|code-oss|codium|cursor|pycharm|idea|webstorm|kate|zed)([. /-]|$)", app):
        topic = "DayLens" if "screen_watcher" in text else "Voxel3D" if "voxel3d" in text else "Programming"
        return Activity("Development", topic, "medium")
    terminal = bool(re.search(r"konsole|alacritty|kitty|foot|gnome-terminal|wezterm|xterm", app))
    if has(r"screen_watcher|daylens watch|daylens/capture|git pull origin|unittest discover|gstreamer error|systemd-run.{0,80}daylens"):
        return Activity("Development", "DayLens" if has(r"daylens|screen_watcher") else "Development tooling", "medium")
    if terminal:
        if has(r"git (status|diff|log|pull|push|commit)|npm (run|install)|python3? -m |traceback|dnf install|pip install"):
            return Activity("Development", "Terminal tooling", "medium")
        return Activity("Unclassified", "Terminal — purpose unknown")
    # A study-related foreground title wins over background recommendations.
    for name, pattern in TOPICS.items():
        if re.search(pattern, title):
            return Activity("Study", name, "medium")
    for name, pattern in TOPICS.items():
        if has(pattern):
            return Activity("Study", name, "medium")
    if has(r"visual studio code|github|stack overflow|traceback|npm run|git commit|typescript|fastapi|railway\.app|voxel3d"):
        topic = "Voxel3D" if has(r"voxel3d") else "Programming"
        return Activity("Development", topic, "medium")
    if has(r"youtube shorts|instagram reels|\breels\b|netflix|twitch"):
        return Activity("Entertainment", "Video or social media", "medium")
    if has(r"youtube"):
        return Activity("Unclassified", "YouTube — purpose unknown")
    if has(r"research paper|abstract.{0,80}introduction|literature review|google scholar|arxiv"):
        return Activity("Study", "Academic research", "medium")
    if has(r"chatgpt|claude\.ai|gemini.google"):
        return Activity("Unclassified", "AI assistant — purpose unknown")
    if has(r"youtube") or "youtube" in title:
        return Activity("Unclassified", "YouTube — purpose unknown")
    if re.search(r"chrome|chromium|firefox|brave|vivaldi|edge|falkon", app):
        return Activity("Unclassified", "Web browsing — purpose unknown")
    if re.search(r"dolphin|nautilus|thunar", app):
        return Activity("Other", "File management", "medium")
    if re.search(r"okular|evince|org.kde.gwenview", app):
        return Activity("Unclassified", "Document or image viewing — purpose unknown")
    return Activity("Unclassified", "Unknown activity")
