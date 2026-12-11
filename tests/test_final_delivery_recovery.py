"""Synthetic handoff formatting checks; no stored course records are read."""
import pytest

from ai_mirror.final_delivery import extract_delivery_links, saved_delivery
from ai_mirror.slack_evidence import capture

FIELDS = ("final_commit", "presentation", "promo_video", "reflection")
COMMIT = "https://github.com/example/recovery/commit/" + "b" * 40


def test_markdown_headings_and_bullets_preserve_explicit_categories():
    presentation = "https://example.com/submitted-presentation"
    video = "https://example.com/submitted-promo"
    reflection = "https://example.com/submitted-reflection"
    links = extract_delivery_links("## Final project handoff\n"
        f"### Exact final commit\n- {COMMIT}\n"
        f"### Presentation / README\n- {presentation}\n"
        f"### Promo video\n- {video}\n"
        f"### Project reflection\n- {reflection}")
    assert links == {"final_commit": [COMMIT], "presentation": [presentation],
                     "promo_video": [video], "reflection": [reflection]}


def test_explicit_submitted_presentation_site_is_preserved_but_product_site_is_not_inferred():
    submitted = "https://example.com/final-presentation"
    product = "https://example.com/live-product"
    links = extract_delivery_links("Final handoff\n"
        f"Live product website: {product}\nPresentation page: {submitted}")
    assert links["presentation"] == [submitted]
    assert all(product not in values for values in links.values())


@pytest.mark.parametrize("url", ["https://youtu.be/synthetic-demo", "https://example.com/demo.mp4"])
def test_video_url_never_fills_presentation_readme_category(url):
    links = extract_delivery_links(f"Final handoff\nPresentation / README: {url}")
    assert links["presentation"] == []
    assert links["promo_video"] == [url]


@pytest.mark.parametrize("url", ["https://github.com/example/recovery",
    "https://github.com/example/recovery/tree/main"])
def test_repository_root_or_branch_never_becomes_exact_final_commit(url):
    links = extract_delivery_links(f"Final repository commit: {url}")
    assert links["final_commit"] == []


def test_trailing_labels_do_not_relax_explicit_nonfinal_context():
    links = extract_delivery_links("Progress update: https://example.com/reference — Promo video\n"
        "Tutorial: https://example.com/guide — Presentation / README")
    assert links == {field: [] for field in FIELDS}


@pytest.mark.parametrize("text", [COMMIT, f"<{COMMIT}>", f"<{COMMIT}|{COMMIT}>",
    f"<{COMMIT}|{COMMIT.removeprefix('https://')}>",
    f"<{COMMIT}|github.com/example/recovery/commit/bbbb…>"])
def test_single_bare_exact_commit_and_slack_url_display_duplicate(text):
    links = extract_delivery_links(text)
    assert links == {field: [COMMIT] if field == "final_commit" else [] for field in FIELDS}


@pytest.mark.parametrize("text", [
    "https://github.com/example/recovery", "https://github.com/example/recovery/tree/main",
    f"Progress update: {COMMIT}", f"{COMMIT} is an earlier build", f"Not the final commit: {COMMIT}",
    f"I am uncertain whether this is ready: {COMMIT}",
])
def test_bare_commit_exception_does_not_accept_root_branch_or_narrative(text):
    assert extract_delivery_links(text) == {field: [] for field in FIELDS}


def test_two_distinct_bare_commits_require_explicit_final_context():
    second = "https://github.com/example/recovery/commit/" + "c" * 40
    assert extract_delivery_links(f"{COMMIT}\n{second}") == {field: [] for field in FIELDS}
    links = extract_delivery_links(f"Final submitted versions:\n{COMMIT}\n{second}")
    assert links["final_commit"] == [COMMIT, second]


def test_bare_commit_saved_projection_still_requires_final_window(store, course):
    store.add_entry("synthetic-before-final-window", "alex", course.sprint, "project_update", COMMIT,
        {"channel": "CGARDEN", "url": "https://example.com/source/pre-final-window"})
    with store.connect() as db:
        db.execute("UPDATE entries SET created_at=? WHERE id=?",
                   ("2026-11-17T23:59:59+00:00", "synthetic-before-final-window"))
    result = saved_delivery(store, next(p for p in course.projects if p.id == "garden"))
    assert result["links"] == {field: [] for field in FIELDS}
    assert result["sources"] == []


@pytest.mark.parametrize(("filename", "expected"), [
    ("Final_Project_Reflection.PDF", "reflection"),
    ("final-presentation.pdf", "presentation"),
    ("Final_README.pdf", "presentation"),
    ("Field_Guide_Reflection.pdf", None),
    ("Build-Journal-Reflection.pdf", None),
    ("untitled.pdf", None),
])
def test_capture_normalizes_only_explicit_artifact_filename_roles(store, course, filename, expected):
    message = {"user": "UALEX", "ts": "1796212800.000001", "text": "", "subtype": "file_share",
        "files": [{"name": filename, "permalink": "https://example.slack.com/files/UALEX/FFICTIONAL",
                   "mimetype": "application/pdf", "url_private": "https://example.com/must-not-retain"}]}
    assert capture(store, course, message, "CGARDEN")
    entry = store.entries(course.sprint)[0]
    files = entry["source"]["files"]
    assert len(files) == 1
    if expected:
        assert files[0].get("role_hint") == expected
    else:
        assert files[0].get("role_hint") not in {"reflection", "presentation"}
    assert filename not in str(entry)
    assert "url_private" not in str(entry)
    assert "must-not-retain" not in str(entry)


@pytest.mark.parametrize(("mime", "hint", "role"), [
    ("application/pdf", "reflection", "reflection"),
    ("application/pdf", "presentation", "presentation"),
    ("video/mp4", "reflection", "promo_video"),
    ("video/quicktime", "presentation", "promo_video"),
    ("application/pdf", "unknown", None),
    ("application/pdf", "final_commit", None),
    ("application/pdf", "", None),
])
def test_bodyless_attachment_projection_uses_narrow_hint_and_video_mime_precedence(store, course, mime, hint, role):
    landing = "https://example.slack.com/files/UALEX/FSYNTHETIC"
    store.add_entry("synthetic-bodyless-file", "alex", course.sprint, "project_update", "",
        {"channel": "CGARDEN", "url": "https://example.com/source/bodyless-file",
         "files": [{"permalink": landing, "mimetype": mime, "role_hint": hint}]})
    with store.connect() as db:
        db.execute("UPDATE entries SET created_at=? WHERE id=?",
                   ("2026-12-02T12:00:00+00:00", "synthetic-bodyless-file"))
    result = saved_delivery(store, next(p for p in course.projects if p.id == "garden"))
    assert result["links"] == {field: [landing] if field == role else [] for field in FIELDS}


def test_bodyless_file_share_payload_may_omit_text_key(store, course):
    message = {"user": "UALEX", "ts": "1796212800.000001", "subtype": "file_share",
        "files": [{"name": "Final_Project_Reflection.pdf", "mimetype": "application/pdf",
                   "permalink": "https://example.slack.com/files/UALEX/FTEXTLESS"}]}
    assert capture(store, course, message, "CGARDEN")
    entry = store.entries(course.sprint)[0]
    assert entry["text"] == ""
    assert entry["source"]["files"][0].get("role_hint") == "reflection"


@pytest.mark.parametrize(("filename", "mime", "text"), [
    ("draft_demo.mp4", "video/mp4", "Final project handoff"),
    ("Field_Guide.pdf", "application/pdf", "Final project reflection"),
    ("Build_Journal.pdf", "application/pdf", "Presentation / README"),
])
def test_explicitly_excluded_filename_cannot_regain_role_from_message_context(store, course, filename, mime, text):
    message = {"user": "UALEX", "ts": "1796212800.000001", "text": text, "subtype": "file_share",
        "files": [{"name": filename, "mimetype": mime,
                   "permalink": "https://example.slack.com/files/UALEX/FEXCLUDED"}]}
    assert capture(store, course, message, "CGARDEN")
    result = saved_delivery(store, next(p for p in course.projects if p.id == "garden"))
    assert result["links"] == {field: [] for field in FIELDS}
    assert filename not in str(store.entries(course.sprint))
