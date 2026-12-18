from core.services.posts import _slugify


def test_slugify_lowercases_and_hyphenates() -> None:
    assert _slugify("Golden Hour Portraits") == "golden-hour-portraits"


def test_slugify_strips_punctuation() -> None:
    assert _slugify("Wow! Best Shot Ever??") == "wow-best-shot-ever"


def test_slugify_collapses_repeated_separators() -> None:
    assert _slugify("  multiple   spaces  ") == "multiple-spaces"


def test_slugify_empty_title_falls_back() -> None:
    assert _slugify("!!!") == "post"
