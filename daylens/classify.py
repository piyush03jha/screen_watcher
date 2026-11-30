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


def classify(text: str) -> Activity:
    text = text.lower()
    def has(pattern):
        return bool(re.search(pattern, text))
    # Conservative suppression: avoid storing any activity for sensitive screens.
    if has(r"password manager|keepass|bitwarden|one.time password|\botp\b|internet banking|private browsing|incognito|recovery phrase|enter your password"):
        return Activity("Private", "Excluded", "high")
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
    return Activity("Unclassified", "Unknown activity")
