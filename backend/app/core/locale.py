"""Request-local UI language, also used by background jobs without an HTTP request."""

from contextvars import ContextVar

locale: ContextVar[str] = ContextVar("locale", default="zh")


def parse_locale(header: str | None) -> str:
    """Prefer the highest supported language weight, then the original header order."""
    best, weight = "zh", 0.0
    for entry in (header or "").lower().split(","):
        tag, *params = entry.strip().split(";")
        lang = tag.strip().split("-")[0]
        if lang not in {"en", "zh"}:
            continue
        try:
            q = float(next((p.strip()[2:] for p in params if p.strip().startswith("q=")), "1"))
        except ValueError:
            continue
        if weight < q <= 1:
            best, weight = lang, q
    return best


def english() -> bool:
    return locale.get() == "en"


def localize(zh: str, en: str) -> str:
    return en if english() else zh
