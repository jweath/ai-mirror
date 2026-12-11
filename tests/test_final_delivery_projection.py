"""Deterministic projection tests using public example fixtures only."""
import socket
from datetime import datetime, timedelta, timezone

import pytest

from ai_mirror.final_delivery import saved_delivery

FIELDS = ("final_commit", "presentation", "promo_video", "reflection")
COMMIT = "https://github.com/example/garden/commit/" + "a" * 40
README = "https://github.com/example/garden/blob/" + "a" * 40 + "/README.md"
VIDEO = "https://example.com/garden-promo"
REFLECTION = "https://example.com/garden-project-reflection"


def add_update(store, course, number, text, *, student="alex", channel="CGARDEN",
               kind="project_update", private=False, sprint=None):
    posted = (datetime(2026, 12, 2, 12, tzinfo=timezone.utc) + timedelta(seconds=number)).isoformat()
    source = {"url": f"https://example.com/messages/{number}", "channel": channel,
              "ts": f"1796000000.{number:06d}", "at": posted}
    store.add_entry(f"synthetic-final/{number}", student, sprint or course.sprint,
                    kind, text, source, private)
    with store.connect() as db:
        db.execute("UPDATE entries SET created_at=? WHERE id=?", (posted, f"synthetic-final/{number}"))
    return source["url"]


def project(course):
    return next(item for item in course.projects if item.id == "garden")


def assert_shape(result):
    assert isinstance(result["status"], str) and result["status"]
    assert set(result["links"]) == set(FIELDS)
    assert all(isinstance(values, list) for values in result["links"].values())
    assert isinstance(result["sources"], list)
    assert len(result["sources"]) == len(set(result["sources"]))


def test_separate_registered_owner_handoff_posts_produce_all_four_links(store, course):
    sources = [
        add_update(store, course, 1, f"Final repository commit: {COMMIT}"),
        add_update(store, course, 2, f"Presentation / README: {README}", student="sam"),
        add_update(store, course, 3, f"Promo video: {VIDEO}"),
        add_update(store, course, 4, f"Project reflection: {REFLECTION}", student="sam"),
    ]
    result = saved_delivery(store, project(course))
    assert_shape(result)
    assert result["links"] == {"final_commit": [COMMIT], "presentation": [README],
                               "promo_video": [VIDEO], "reflection": [REFLECTION]}
    assert set(result["sources"]) == set(sources)


@pytest.mark.parametrize("changes", [
    {"student": "not-enrolled"}, {"student": "lee"}, {"channel": "CREPAIR"},
    {"channel": None}, {"kind": "journal"}, {"kind": "muddiest_point"},
    {"kind": "exit_ticket"}, {"private": True}, {"sprint": "earlier-sprint"},
])
def test_owner_project_channel_kind_privacy_and_sprint_are_all_bound(store, course, changes):
    valid_source = add_update(store, course, 1, f"Project reflection: {REFLECTION}")
    rejected = "https://example.com/must-not-project"
    rejected_source = add_update(store, course, 2, f"Project reflection: {rejected}", **changes)
    result = saved_delivery(store, project(course))
    assert_shape(result)
    assert result["links"]["reflection"] == [REFLECTION]
    assert valid_source in result["sources"]
    assert rejected_source not in result["sources"]
    assert rejected not in str(result)


def test_exact_commit_link_and_readme_are_not_replaced_by_repository_or_branch(store, course):
    add_update(store, course, 1, "Final repository: https://github.com/example/garden\n"
               "Final branch: https://github.com/example/garden/tree/main")
    add_update(store, course, 2, f"Final repository commit: <{COMMIT}|Final commit>\n"
               f"Presentation/README: <{README}|README>")
    result = saved_delivery(store, project(course))
    assert result["links"]["final_commit"] == [COMMIT]
    assert result["links"]["presentation"] == [README]
    assert "https://github.com/example/garden" not in result["links"]["final_commit"]


def test_readme_fragment_and_separately_labeled_links_in_slack_markup(store, course):
    readme = "https://github.com/example/garden#readme"
    video = "https://example.com/promo?view=1&mode=preview"
    add_update(store, course, 1, f"Final handoff\nPresentation / README: <{readme}|Presentation>\n"
               "Promo video: <https://example.com/promo?view=1&amp;mode=preview|Watch>\n"
               f"Reflection: <{REFLECTION}|Read>")
    result = saved_delivery(store, project(course))
    assert result["links"]["presentation"] == [readme]
    assert result["links"]["promo_video"] == [video]
    assert result["links"]["reflection"] == [REFLECTION]


@pytest.mark.parametrize("text", [
    f"Today's progress commit: {COMMIT}",
    f"Progress commit:\n{COMMIT}",
    "Tutorial video: https://youtu.be/synthetic-tutorial",
    "Tutorial video:\nhttps://youtu.be/synthetic-tutorial",
    "Example README: https://github.com/example/garden#readme",
    "Draft promo video: https://example.com/draft.mp4",
    "Old video: https://vimeo.com/123456789",
    f"This is not the final commit: {COMMIT}",
    f"Here is an update: {COMMIT}",
    "This was useful: https://youtu.be/synthetic-reference",
])
def test_progress_tutorial_or_generic_structural_links_are_not_final_handoffs(store, course, text):
    add_update(store, course, 1, text)
    result = saved_delivery(store, project(course))
    assert result["links"] == {field: [] for field in FIELDS}
    assert result["sources"] == []


def test_explicit_standalone_final_commit_and_separate_role_headings_are_accepted(store, course):
    add_update(store, course, 1, f"Final commit: <{COMMIT}|View commit>")
    add_update(store, course, 2, f"Presentation / README:\n{README}")
    add_update(store, course, 3, f"Promo video:\n{VIDEO}")
    add_update(store, course, 4, f"Project reflection:\n{REFLECTION}", student="sam")
    result = saved_delivery(store, project(course))
    assert result["links"] == {"final_commit": [COMMIT], "presentation": [README],
                               "promo_video": [VIDEO], "reflection": [REFLECTION]}


def test_multiple_individual_project_reflections_are_retained_without_duplicates(store, course):
    second = "https://example.com/second-project-reflection"
    add_update(store, course, 1, f"Final project reflection: {REFLECTION}")
    add_update(store, course, 2, f"Project reflection: {second}", student="sam")
    add_update(store, course, 3, f"Project reflection: {REFLECTION}")
    result = saved_delivery(store, project(course))
    assert set(result["links"]["reflection"]) == {REFLECTION, second}
    assert len(result["links"]["reflection"]) == 2
    assert len(result["sources"]) == len(set(result["sources"]))


def test_later_owner_revision_replaces_its_role_but_preserves_teammate_and_other_roles(store, course):
    old = "https://example.com/old-project-reflection"
    teammate = "https://example.com/teammate-project-reflection"
    revised = "https://example.com/revised-project-reflection"
    supplement = "https://example.com/reflection-supplement"
    add_update(store, course, 1, f"Final repository commit: {COMMIT}\nProject reflection: {old}")
    add_update(store, course, 2, f"Project reflection: {teammate}", student="sam")
    add_update(store, course, 3, f"Project reflection: {revised}\nProject reflection: {supplement}")
    result = saved_delivery(store, project(course))
    assert result["links"]["final_commit"] == [COMMIT]
    assert set(result["links"]["reflection"]) == {revised, supplement, teammate}
    assert old not in result["links"]["reflection"]


def test_field_guide_journal_and_unlabeled_links_do_not_become_project_reflections(store, course):
    add_update(store, course, 1, "Individual Field Guide reflection: https://example.com/field-guide")
    add_update(store, course, 2, "Build Journal reflection: https://example.com/build-journal")
    add_update(store, course, 3, "See https://example.com/random-reflection and https://example.com/video")
    add_update(store, course, 4, "Field Guide: https://example.com/individual-guide\n"
               f"Final project reflection: {REFLECTION}")
    result = saved_delivery(store, project(course))
    assert result["links"]["reflection"] == [REFLECTION]
    assert result["links"]["promo_video"] == []
    assert all(value not in str(result) for value in ["field-guide", "build-journal", "random-reflection",
                                                    "individual-guide", "https://example.com/video"])


def test_current_project_private_pin_can_supply_explicit_handoff_links(store, course):
    source = "https://example.com/instructor-record"
    store.set(f"pin/{course.sprint}/garden", {"pin": {"shared": False,
        "goal": f"Final repository commit: {COMMIT}\nPresentation / README: {README}",
        "next_test": f"Promo video: {VIDEO}\nProject reflection: {REFLECTION}",
        "commitment": "", "source_url": source, "source_kind": "instructor_note"},
        "updated_at": "2026-12-01T12:00:00+00:00"})
    store.set(f"pin/{course.sprint}/repair", {"pin": {"shared": False,
        "goal": "Project reflection: https://example.com/other-project", "source_url": source}})
    store.set("pin/earlier-sprint/garden", {"pin": {"shared": False,
        "goal": "Project reflection: https://example.com/old-reflection", "source_url": source}})
    result = saved_delivery(store, project(course))
    assert result["links"] == {"final_commit": [COMMIT], "presentation": [README],
                               "promo_video": [VIDEO], "reflection": [REFLECTION]}
    assert result["sources"] == [source]


@pytest.mark.parametrize("url", ["http://example.com/file", "javascript:alert(1)",
    "https://person:secret@example.com/file", "https://example.com/file?token=secret"])
def test_unsafe_artifact_links_never_enter_projection(store, course, url):
    add_update(store, course, 1, f"Final project reflection: {url}")
    result = saved_delivery(store, project(course))
    assert result["links"]["reflection"] == []
    assert "secret" not in str(result)


def test_saved_projection_does_not_fetch_send_or_modify_existing_records(store, course, monkeypatch):
    add_update(store, course, 1, f"Final repository commit: {COMMIT}")
    with store.connect() as db:
        before = list(db.iterdump())

    def forbidden(*args, **kwargs):
        raise AssertionError("Projection must not use network or mutation APIs")

    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    for method in ["set", "add_entry", "audit", "enqueue", "save_course"]:
        monkeypatch.setattr(store, method, forbidden)
    result = saved_delivery(store, project(course))
    assert result["links"]["final_commit"] == [COMMIT]
    with store.connect() as db:
        assert list(db.iterdump()) == before
