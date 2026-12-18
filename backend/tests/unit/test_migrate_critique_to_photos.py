from scripts.migrate_critique_to_photos import _parse_ai_notes


def test_parse_single_photo_block() -> None:
    content = (
        "Opening framing paragraph about the set.\n\n"
        "### C0KY — food stall window with festoon bulbs\n\n"
        "This is a warm evening stall shot.\n\n"
        "7/10 — solid warm light."
    )
    parsed = _parse_ai_notes(content)

    assert parsed.intro == "Opening framing paragraph about the set."
    assert len(parsed.segments) == 1
    segment = parsed.segments[0]
    assert segment.codes == ["C0KY"]
    assert segment.critique_title == "food stall window with festoon bulbs"
    assert segment.body == "This is a warm evening stall shot.\n\n7/10 — solid warm light."
    assert parsed.trailing_wrapup == ""


def test_parse_multiple_photos_preserves_order() -> None:
    content = "### AAAA — first\n\nFirst body.\n\n### BBBB — second\n\nSecond body."
    parsed = _parse_ai_notes(content)

    assert [s.codes for s in parsed.segments] == [["AAAA"], ["BBBB"]]
    assert parsed.segments[0].body == "First body."
    assert parsed.segments[1].body == "Second body."


def test_parse_multi_code_heading_extracts_all_codes() -> None:
    content = "### LM4E / 69PA — convex mirror reflecting the market\n\nShared body text."
    parsed = _parse_ai_notes(content)

    assert len(parsed.segments) == 1
    assert parsed.segments[0].codes == ["LM4E", "69PA"]
    assert parsed.segments[0].body == "Shared body text."


def test_parse_trailing_wrapup_section() -> None:
    content = (
        "### R90C — cat statue, tight portrait crop\n\n"
        "An even tighter crop.\n\n"
        "6.5/10 — the tightest, cleanest version.\n\n"
        "## Looking across these photos\n\n"
        "A real pattern across the set, and one thing to try next time."
    )
    parsed = _parse_ai_notes(content)

    assert len(parsed.segments) == 1
    assert parsed.segments[0].body == (
        "An even tighter crop.\n\n6.5/10 — the tightest, cleanest version."
    )
    assert parsed.trailing_wrapup == (
        "## Looking across these photos\n\n"
        "A real pattern across the set, and one thing to try next time."
    )


def test_parse_strips_batch_dividers() -> None:
    content = (
        "## Batch 1\n\n"
        "### AAAA — first\n\nFirst body.\n\n"
        "## Batch 2\n\n"
        "### BBBB — second\n\nSecond body."
    )
    parsed = _parse_ai_notes(content)

    assert parsed.intro == ""
    assert [s.codes for s in parsed.segments] == [["AAAA"], ["BBBB"]]
    assert parsed.segments[0].body == "First body."
    assert parsed.segments[1].body == "Second body."
    assert parsed.trailing_wrapup == ""


def test_parse_heading_with_no_code_has_empty_codes_list() -> None:
    content = "### Not a real code heading\n\nSome text."
    parsed = _parse_ai_notes(content)

    assert len(parsed.segments) == 1
    assert parsed.segments[0].codes == []
    assert parsed.segments[0].heading_line == "Not a real code heading"
    assert parsed.segments[0].body == "Some text."


def test_parse_wrapup_written_as_its_own_h3_heading_is_a_codeless_segment() -> None:
    """Real data: many posts write the cross-photo synthesis as its own
    '### Looking across this set' (H3) heading rather than an embedded
    '## ' line in the last photo block. The parser must not lose this text
    — it should come back as an ordinary codeless Segment (build_plan is
    responsible for preserving codeless segments in the section)."""
    content = (
        "### AAAA — first\n\nFirst body.\n\n"
        "### Looking across this set\n\n"
        "A pattern worth naming across these shots."
    )
    parsed = _parse_ai_notes(content)

    assert [s.codes for s in parsed.segments] == [["AAAA"], []]
    assert parsed.segments[1].heading_line == "Looking across this set"
    assert parsed.segments[1].body == "A pattern worth naming across these shots."
    assert parsed.trailing_wrapup == ""


def test_parse_no_headings_at_all_is_pure_intro() -> None:
    content = "Just some plain post-level prose, no photo headings at all."
    parsed = _parse_ai_notes(content)

    assert parsed.intro == content
    assert parsed.segments == []
    assert parsed.trailing_wrapup == ""
