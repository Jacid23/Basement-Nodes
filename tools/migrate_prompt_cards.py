"""Pack the local WebP examples and their prompts into standalone PNG cards."""

from collections import Counter
from io import BytesIO
import json
from pathlib import Path

from PIL import Image, PngImagePlugin


PACKAGE = Path(__file__).resolve().parents[1]
# Match the runtime location for both a Git install and a development checkout.
DESTINATION = ((PACKAGE.parent.parent / "Basement") if PACKAGE.parent.name == "custom_nodes"
               else PACKAGE.parent) / "Prompt Library"
KEY = "BasementPrompt"
DIRECTORIES = {
    "framing": "Camera/Framing",
    "camera_angle": "Camera/Angle",
    "composition": "Camera/Composition",
    "lighting": "Lighting",
    "location": "Scenes",
    "theme": "Themes",
}


def plan(package, destination):
    rows = json.loads((package / "visual_catalog.local.json").read_text(encoding="utf-8"))
    originals = (package / "visual_thumbnails.local").resolve()
    thumbnails = {}
    for path in originals.rglob("*.webp"):
        if path.stem in thumbnails or not path.resolve().is_relative_to(originals):
            raise ValueError(f"Ambiguous thumbnail {path}")
        thumbnails[path.stem] = path

    cards = {}
    for row in rows:
        if set(row) != {"field", "label", "group", "text"} or not all(isinstance(v, str) for v in row.values()):
            raise ValueError("Expected field, label, group and text strings for every prompt")
        field, label, group = row["field"], row["label"], row["group"]
        for component in (label, group):
            if component in {"", ".", ".."} or any(c in component for c in '/\\:*?"<>|\0'):
                raise ValueError(f"Invalid card path component {component!r}")
        folder = destination / DIRECTORIES[field]
        if field == "location":
            folder /= group
        card = folder / f"{label}.png"
        if card in cards or not card.resolve().is_relative_to(destination):
            raise ValueError(f"Conflicting card path {card}")
        photo = thumbnails.pop(label, None)
        if photo is None:
            raise ValueError(f"Missing or duplicate thumbnail for {label}")
        payload = json.dumps({"version": 1, **row}, ensure_ascii=False, separators=(",", ":"))
        cards[card] = (photo, payload)
    if thumbnails:
        raise ValueError(f"{len(thumbnails)} thumbnails have no prompt")
    return cards


def verify(card, photo, payload):
    with Image.open(photo, formats=["WEBP"]) as original, Image.open(card, formats=["PNG"]) as saved:
        if saved.mode != original.mode or saved.size != original.size or saved.tobytes() != original.tobytes():
            raise ValueError(f"Different pixels in {card}")
        if (saved.info != {KEY: payload} or not isinstance(saved.text[KEY], PngImagePlugin.iTXt)
                or json.loads(saved.text[KEY]) != json.loads(payload)):
            raise ValueError(f"Different prompt metadata in {card}")


def migrate(package=PACKAGE, destination=DESTINATION):
    destination = destination.resolve()
    cards = plan(package, destination)
    pending = []
    for card, (photo, payload) in cards.items():
        if card.exists():
            verify(card, photo, payload)
        else:
            pending.append(card)

    for card in pending:
        photo, payload = cards[card]
        metadata = PngImagePlugin.PngInfo()
        metadata.add_itxt(KEY, payload)
        buffer = BytesIO()
        with Image.open(photo, formats=["WEBP"]) as image:
            image.load()
            image.info.clear()
            image.save(buffer, format="PNG", pnginfo=metadata)
        card.parent.mkdir(parents=True, exist_ok=True)
        with card.open("xb") as output:
            output.write(buffer.getbuffer())
        verify(card, photo, payload)

    counts = Counter(card.parent.relative_to(destination) for card in cards)
    print(f"Created {len(pending)} cards, verified {len(cards)} in {destination}")
    for folder, count in sorted(counts.items()):
        print(f"{count:3d}  {folder}")


if __name__ == "__main__":
    migrate()
