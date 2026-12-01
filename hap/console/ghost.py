"""The ghost panel: an original ASCII ghost that "watches". Decoration only: no data, no keys."""

BODY = (
    "   .-----.",
    "  /       \\",
    " |  {e}   {e}  |",
    " |   {m}   |",
    " |         |",
    " |         |",
    " |/\\/\\/\\/\\/|",
    "  \\/\\/\\/\\/",
)

# (eye, mouth) by the status of the selected request; "idle" when nothing is selected.
FACES = {
    "pending": ("o", " o "),
    "approved": ("^", "\\_/"),
    "denied": ("x", "/-\\"),
    "expired": ("-", " - "),
    "idle": ("o", " o "),
}
CAPTION = {
    "pending": "watching",
    "approved": "pleased",
    "denied": "unimpressed",
    "expired": "asleep",
    "idle": "watching",
}
MIN_WIDTH = 100


def ghost_art(status: str | None) -> str:
    """The ghost for a request status (any other value or None gives the idle face)."""
    key = status if status in FACES else "idle"
    eye, mouth = FACES[key]
    lines = [line.format(e=eye, m=mouth) for line in BODY]
    return "\n".join([*lines, "", f"   {CAPTION[key]}"])
