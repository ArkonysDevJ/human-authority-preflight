"""The ghost panel: a Braille silhouette that "watches". Decoration only: no data, no keys."""

# Drawing designed with Gemini in Antigravity from a 32 x 36 dot grid; embedded unchanged.
ART = {
    "idle": (
        "⠀⠀⠀⠀⠀⢀⢴⣽⣯⡦⡀⠀⠀⠀⠀⠀",
        "⠀⠀⠀⢀⢴⠽⠟⠛⠛⠻⠯⡦⡀⠀⠀⠀",
        "⠀⢀⢽⡇⣠⠤⣄⠀⠀⣠⠤⣄⢸⡯⡀⠀",
        "⢀⢵⢿⡇⠙⠛⠋⠀⠀⠙⠛⠋⢸⡿⡮⡀",
        "⠀⢙⢿⣿⢿⣷⢶⣶⣶⡶⣾⡿⣿⡿⡋⠀",
        "⠀⠀⢝⣿⢿⣿⢿⣿⣿⡿⣿⡿⣿⡫⠀⠀",
        "⠀⠀⢙⢅⢑⣿⢅⢽⡯⡨⣿⡊⡨⡋⠀⠀",
        "⠀⠀⠐⠅⠀⢽⠁⢽⡯⠈⡯⠀⠨⠂⠀⠀",
        "⠀⠀⠀⠁⠀⠕⠀⢐⡂⠀⠪⠀⠈⠀⠀⠀",
    ),
    "pending": (
        "⠀⠀⠀⠀⠀⣠⣶⣿⣿⣶⣄⠀⠀⠀⠀⠀",
        "⠀⠀⠀⣠⣾⠿⠟⠛⠛⠻⠿⣷⣄⠀⠀⠀",
        "⠀⢠⣿⡇⣴⠶⣦⠀⠀⣴⠶⣦⢸⣿⡄⠀",
        "⢠⣿⣿⡇⠻⠶⠟⠀⠀⠻⠶⠟⢸⣿⣿⡄",
        "⠈⢻⣿⣿⣿⣷⣶⣶⣶⣶⣾⣿⣿⣿⡟⠁",
        "⠀⠈⢿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡿⠁⠀",
        "⠀⠀⢹⣿⢻⣿⢟⢿⡿⡻⣿⡟⣿⡏⠀⠀",
        "⠀⠀⠘⡏⠈⣿⠃⢽⡯⠘⣿⠁⢹⠃⠀⠀",
        "⠀⠀⠀⠁⠀⠝⠀⢸⡇⠀⠫⠀⠈⠀⠀⠀",
    ),
    "approved": (
        "⠀⠀⠀⠀⠀⢠⣴⣿⣿⣦⡄⠀⠀⠀⠀⠀",
        "⠀⠀⠀⢠⣼⠿⠟⠛⠛⠻⠿⣧⡄⠀⠀⠀",
        "⠀⢀⢽⡇⣠⠤⣄⠀⠀⣠⠤⣄⢸⡯⡀⠀",
        "⢀⢽⣿⡇⠁⠀⠈⠀⠀⠁⠀⠈⢸⣿⡯⡀",
        "⠈⢙⢿⣿⣿⣷⣶⣶⣶⣶⣾⣿⣿⡿⡋⠁",
        "⠀⠀⢽⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡯⠀⠀",
        "⠀⠀⢙⢕⢑⣿⢅⢽⡯⡨⣿⡊⡪⡋⠀⠀",
        "⠀⠀⠐⠅⠀⢽⠁⢽⡯⠈⡯⠀⠨⠂⠀⠀",
        "⠀⠀⠀⠁⠀⠕⠀⢐⡂⠀⠪⠀⠈⠀⠀⠀",
    ),
    "executed": (
        "⠀⠀⠀⠀⠀⢀⢔⢕⡪⡢⡀⠀⠀⠀⠀⠀",
        "⠀⠀⠀⢀⢔⠕⠕⠑⠊⠪⠪⡢⡀⠀⠀⠀",
        "⠀⢀⢕⠅⠀⠀⠀⠀⠀⠀⠀⠀⠨⡪⡀⠀",
        "⢀⢕⢕⠅⠙⠛⠋⠀⠀⠙⠛⠋⠨⡪⡪⡀",
        "⠀⢑⢕⢕⢕⢕⢔⢔⡢⡢⡪⡪⡪⡪⡊⠀",
        "⠀⠀⢕⢕⢕⢕⢕⢕⡪⡪⡪⡪⡪⡪⠀⠀",
        "⠀⠀⢑⢕⢑⢕⢅⢕⡪⡨⡪⡊⡪⡊⠀⠀",
        "⠀⠀⠐⠅⠀⢕⠁⢕⡪⠈⡪⠀⠨⠂⠀⠀",
        "⠀⠀⠀⠁⠀⠕⠀⢐⡂⠀⠪⠀⠈⠀⠀⠀",
    ),
    "denied": (
        "⠀⠀⠀⠀⠀⢠⣶⣿⣿⣶⡄⠀⠀⠀⠀⠀",
        "⠀⠀⠀⢠⣾⠿⠟⠛⠛⠻⠿⣷⡄⠀⠀⠀",
        "⠀⢠⣿⡇⣤⣤⣤⠄⠠⣤⣤⣤⢸⣿⡄⠀",
        "⢠⣽⣿⡇⠀⠉⠁⠀⠀⠈⠉⠀⢸⣿⣯⡄",
        "⠈⢹⣿⣿⣿⣷⣶⣶⣶⣶⣾⣿⣿⣿⡏⠁",
        "⠀⠈⢿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡿⠁⠀",
        "⠀⠀⢹⢷⢻⣿⢅⢽⡯⡨⣿⡟⡾⡏⠀⠀",
        "⠀⠀⠘⠍⠈⢽⠃⢽⡯⠘⡯⠁⠩⠃⠀⠀",
        "⠀⠀⠀⠁⠀⠝⠀⢸⡇⠀⠫⠀⠈⠀⠀⠀",
    ),
    "expired": (
        "⠀⠀⠀⠀⠀⠀⢐⠍⠩⡂⠀⠀⠀⠀⠀⠀",
        "⠀⠀⠀⠀⠄⠕⠑⠁⠈⠊⠪⠠⠀⠀⠀⠀",
        "⠀⠀⠅⠅⡠⠀⢄⠀⠀⡠⠀⢄⠨⠨⠀⠀",
        "⠠⢆⠅⠅⠈⠐⠁⠀⠀⠈⠂⠁⠨⠨⡰⠄",
        "⠀⠡⠅⠅⠕⢔⢔⠄⠠⡢⡢⠪⠨⠨⠌⠀",
        "⠀⠀⡁⠅⠕⢕⢕⠅⠨⡪⡪⠪⠨⢈⠀⠀",
        "⠀⠀⠑⠥⢃⢕⠁⠅⠨⠈⡪⡘⠬⠊⠀⠀",
        "⠀⠀⠈⠅⠀⢇⠁⠁⠈⠈⡸⠀⠨⠁⠀⠀",
        "⠀⠀⠀⠀⠀⠁⠀⠐⠂⠀⠈⠀⠀⠀⠀⠀",
    ),
    "failed": (
        "⠀⠀⠀⠀⠀⣠⣤⣭⣧⣴⣄⠀⠀⠀⠀⠀",
        "⠀⠀⠀⠠⠼⠶⠗⠓⠒⠳⠷⡶⢄⠀⠀⠀",
        "⠀⢠⣚⡇⡔⣒⢢⠀⠀⣀⣀⡀⢘⣟⡀⠀",
        "⢠⢭⣭⡅⠣⠥⠜⠀⠀⠐⠦⠒⢨⣭⣤⠄",
        "⠈⢱⡲⠷⠷⡶⠆⠠⠀⠶⠶⡶⠷⠷⡒⠁",
        "⠀⠈⣚⣟⣟⠋⢀⣟⣃⠈⢟⣛⣟⢿⠀⠀",
        "⠀⠀⢨⣭⠉⢠⢍⢭⣯⠥⠈⡀⢭⠅⠀⠀",
        "⠀⠀⠐⠌⠈⡲⠁⢴⡶⠈⢷⠀⢡⠀⠀⠀",
        "⠀⠀⠀⠁⠀⠚⠀⢸⡂⠀⠙⠀⠈⠀⠀⠀",
    ),
}

COLOR = {
    "idle": "#67d4f4",
    "pending": "#f5c542",
    "approved": "#4ade80",
    "executed": "#8b95f6",
    "denied": "#f25555",
    "expired": "#8492a6",
    "failed": "#e85db8",
}

CAPTION = {
    "idle": "watching",
    "pending": "vigilant",
    "approved": "sanctioned",
    "executed": "fulfilled",
    "denied": "refused",
    "expired": "dissolved",
    "failed": "disturbed",
}

MIN_WIDTH = 100


def _key(status: str | None) -> str:
    return status if status in ART else "idle"


def ghost_art(status: str | None) -> str:
    """The ghost for a request status (any other value or None gives the idle drawing)."""
    key = _key(status)
    return "\n".join([*ART[key], "", f"   {CAPTION[key]}"])


def ghost_color(status: str | None) -> str:
    """The text colour (#rrggbb) for a request status (any other value or None gives idle)."""
    return COLOR[_key(status)]
