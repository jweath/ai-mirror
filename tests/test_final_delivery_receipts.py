"""Synthetic supplemental-receipt projection and owner-only boundary tests."""
import json
from dataclasses import replace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_dashboard import ORIGIN, PREFIX, seed_session

from ai_mirror.dashboard import create_dashboard
from ai_mirror.final_delivery import saved_delivery

FIELDS = ("final_commit", "presentation", "promo_video", "reflection")


def synthetic_links(project_id, role, count):
    if role == "final_commit":
        return [f"https://github.com/example/{project_id}/commit/{index + 1:040x}" for index in range(count)]
    return [f"https://example.com/{project_id}/{role}/{index + 1}" for index in range(count)]


def ref_set(results):
    return {(project_id, field, url) for project_id, result in results.items()
            for field, values in result["links"].items() for url in values}


def all_results(store, course):
    return {project.id: saved_delivery(store, project) for project in course.projects}


def dump(store):
    with store.connect() as db:
        return list(db.iterdump())


def preserved_records(store):
    with store.connect() as db:
        settings = [tuple(row) for row in db.execute(
            "SELECT * FROM settings WHERE key LIKE 'pin/%' OR key LIKE 'showcase/%' ORDER BY key")]
        history = [tuple(row) for row in db.execute("SELECT * FROM pin_history ORDER BY id")]
    return settings, history


@pytest.fixture
def supplemental_setup(store, course):
    first, second, third = course.projects[:3]
    # First project has four empty target roles; second has an empty presentation.
    allocations = {
        second.id: {"final_commit": 12, "presentation": 0, "promo_video": 12, "reflection": 12},
        third.id: {"final_commit": 12, "presentation": 12, "promo_video": 0, "reflection": 1},
    }
    for number, project in enumerate((second, third), 1):
        owner = next(student for student in course.students if student.project_id == project.id)
        lines = ["Final submitted handoff"]
        for field, count in allocations[project.id].items():
            label = {"final_commit": "Final commit", "presentation": "Presentation / README",
                     "promo_video": "Promo video", "reflection": "Project reflection"}[field]
            lines.extend(f"{label}: {url}" for url in synthetic_links(project.id, field, count))
        store.add_entry(f"synthetic-baseline/{number}", owner.id, course.sprint, "project_update",
            "\n".join(lines), {"channel": project.channel_id,
                               "url": f"https://example.com/source/baseline/{number}"})
        with store.connect() as db:
            db.execute("UPDATE entries SET created_at=? WHERE id=?",
                       ("2026-12-02T12:00:00+00:00", f"synthetic-baseline/{number}"))
    # Existing shared and private records must survive untouched.
    for project, shared in ((first, False), (second, True)):
        value = {"pin": {"shared": shared, "goal": "Preserve this original course note",
                         "source_url": "https://example.com/source/preserved-note",
                         "source_kind": "instructor_note"}, "updated_at": "2026-12-03T12:00:00+00:00"}
        store.set(f"pin/{course.sprint}/{project.id}", value)
        with store.connect() as db:
            db.execute("INSERT INTO pin_history VALUES (?,?,?,?,?)",
                (f"synthetic-history/{project.id}", course.sprint, project.id, json.dumps(value), value["updated_at"]))
    store.set(f"showcase/{course.id}/{first.id}", {"profile": {"shared": True,
        "name": "Synthetic public showcase", "sources": [{"url": "https://example.com/source/showcase"}]},
        "updated_at": "2026-12-03T12:00:00+00:00"})
    baseline = all_results(store, course)
    assert len(ref_set(baseline)) == 61
    metadata = {}
    for project, roles, receipt in ((first, FIELDS, "c" * 64), (second, ("presentation",), "d" * 64)):
        links = {field: synthetic_links("supplemental-" + project.id, field, 1) if field in roles else []
                 for field in FIELDS}
        metadata[project.id] = {"schema_version": 1, "course_id": course.id, "project_id": project.id,
            "links": links, "receipt_sha256s": [receipt], "verified_at": "2026-12-11T12:00:00+00:00"}
    return {"baseline": baseline, "metadata": metadata, "first": first, "second": second}


def stage(store, course, metadata):
    for project_id, value in metadata.items():
        store.set(f"final_delivery/{course.id}/{project_id}", value)


def test_five_synthetic_supplemental_slots_preserve_all_61_baseline_references(store, course, supplemental_setup):
    setup = supplemental_setup
    original_records = preserved_records(store)
    stage(store, course, setup["metadata"])
    assert preserved_records(store) == original_records
    before_projection = dump(store)
    after = all_results(store, course)
    assert len(ref_set(after)) == 66
    assert ref_set(setup["baseline"]) <= ref_set(after)
    for project_id, baseline in setup["baseline"].items():
        assert after[project_id]["sources"] == baseline["sources"]
    for project_id, metadata in setup["metadata"].items():
        assert after[project_id]["receipt_sha256s"] == metadata["receipt_sha256s"]
    assert all_results(store, course) == after
    assert dump(store) == before_projection
    assert preserved_records(store) == original_records


def test_duplicate_supplemental_links_are_idempotent_and_missing_key_keeps_baseline(store, course, supplemental_setup):
    setup = supplemental_setup
    assert all_results(store, course) == setup["baseline"]
    metadata = setup["metadata"]
    for value in metadata.values():
        for field in FIELDS:
            value["links"][field] *= 2
    stage(store, course, metadata)
    projected = all_results(store, course)
    assert len(ref_set(projected)) == 66
    assert all(len(values) == len(set(values)) for result in projected.values() for values in result["links"].values())
    assert all_results(store, course) == projected


@pytest.mark.parametrize(("field", "invalid"), [
    ("schema_version", 2), ("course_id", "wrong-course"), ("project_id", "wrong-project"),
    ("receipt_sha256s", ["not-a-sha"]), ("verified_at", "2026-12-11T12:00:00"),
    ("verified_at", "not-a-time"),
    ("links", {"reflection": ["http://example.com/unsafe"]}),
    ("links", {"reflection": ["https://person:secret@example.com/unsafe"]}),
])
def test_malformed_or_mismatched_metadata_fails_closed(store, course, supplemental_setup, field, invalid):
    setup = supplemental_setup
    project = setup["first"]
    value = dict(setup["metadata"][project.id])
    value[field] = invalid
    store.set(f"final_delivery/{course.id}/{project.id}", value)
    with pytest.raises(ValueError):
        saved_delivery(store, project)


def test_other_course_or_unknown_project_metadata_cannot_enter_projection(store, course, supplemental_setup):
    setup = supplemental_setup
    value = setup["metadata"][setup["first"].id]
    store.set(f"final_delivery/another-course/{setup['first'].id}", value)
    store.set(f"final_delivery/{course.id}/unknown-project", value)
    assert all_results(store, course) == setup["baseline"]


def test_supplemental_api_keeps_exact_owner_boundary_and_ordinary_surfaces_clean(settings, store, course, supplemental_setup):
    setup = supplemental_setup
    stage(store, course, setup["metadata"])
    configured = replace(settings, final_delivery_owner_workspace_id=course.workspace_id,
                         final_delivery_owner_user_id=course.instructor_slack_ids[0])
    supplemental_urls = [url for metadata in setup["metadata"].values()
                         for values in metadata["links"].values() for url in values]
    path = PREFIX + f"/api/instructor/projects/{setup['first'].id}/final-delivery"
    outer = FastAPI()
    outer.mount(PREFIX, create_dashboard(configured, store))
    with TestClient(outer, base_url=ORIGIN, follow_redirects=False) as client:
        assert client.get(path).status_code == 401
        seed_session(client, store, course.students[0].slack_id)
        assert client.get(path).status_code == 403
        assert all(url not in client.get(PREFIX + "/api/board").text for url in supplemental_urls)
        course.instructor_slack_ids.append("UOTHERINSTRUCTOR")
        store.save_course(course)
        seed_session(client, store, "UOTHERINSTRUCTOR")
        assert client.get(path).status_code == 403
        seed_session(client, store, course.instructor_slack_ids[0])
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["links"] == setup["metadata"][setup["first"].id]["links"]
        assert response.json()["receipt_sha256s"] == ["c" * 64]
        for route in ("/api/board", "/", "/assets/final-delivery.js", "/assets/course.js"):
            ordinary = client.get(PREFIX + route)
            assert ordinary.status_code == 200
            assert all(url not in ordinary.text for url in supplemental_urls)


def test_invalid_receipt_metadata_returns_generic_owner_api_error(settings, store, course, supplemental_setup):
    project = supplemental_setup["first"]
    store.set(f"final_delivery/{course.id}/{project.id}", {"schema_version": "PRIVATE_INVALID_VALUE"})
    configured = replace(settings, final_delivery_owner_workspace_id=course.workspace_id,
                         final_delivery_owner_user_id=course.instructor_slack_ids[0])
    outer = FastAPI()
    outer.mount(PREFIX, create_dashboard(configured, store))
    with TestClient(outer, base_url=ORIGIN) as client:
        seed_session(client, store, course.instructor_slack_ids[0])
        response = client.get(PREFIX + f"/api/instructor/projects/{project.id}/final-delivery")
        assert response.status_code == 503
        assert "PRIVATE_INVALID_VALUE" not in response.text


def attachment_metadata(setup):
    """General synthetic five-slot case: three direct links and two email refs."""
    metadata = json.loads(json.dumps(setup["metadata"]))
    first = metadata[setup["first"].id]
    first["links"]["promo_video"] = []
    first["links"]["reflection"] = []
    first["attachment_receipts"] = {
        "promo_video": [{"url": "https://outlook.office365.com/owa/?ItemID=SYNTHETIC-VIDEO&amp;viewmodel=ReadMessageItem",
                         "filename": "Synthetic Promo.mp4"}],
        "reflection": [{"url": "https://outlook.office365.com/owa/?ItemID=SYNTHETIC-REFLECTION&viewmodel=ReadMessageItem",
                        "filename": "Synthetic Reflection.pdf"}],
    }
    return metadata


def test_three_direct_links_and_two_email_receipts_populate_five_slots_without_replacing_61(store, course, supplemental_setup):
    setup = supplemental_setup
    metadata = attachment_metadata(setup)
    originals = preserved_records(store)
    stage(store, course, metadata)
    before_projection = dump(store)
    projected = all_results(store, course)
    assert len(ref_set(projected)) == 64
    assert ref_set(setup["baseline"]) <= ref_set(projected)
    first = projected[setup["first"].id]
    attachments = first["attachment_receipts"]
    assert sum(len(values) for values in attachments.values()) == 2
    assert attachments["promo_video"][0]["url"] == (
        "https://outlook.office365.com/owa/?ItemID=SYNTHETIC-VIDEO&viewmodel=ReadMessageItem")
    assert first["links"]["promo_video"] == first["links"]["reflection"] == []
    populated = sum(not setup["baseline"][pid]["links"][role] and
                    bool(projected[pid]["links"][role] or projected[pid].get("attachment_receipts", {}).get(role))
                    for pid in metadata for role in FIELDS)
    assert populated == 5
    for pid, baseline in setup["baseline"].items():
        assert projected[pid]["sources"] == baseline["sources"]
    assert all_results(store, course) == projected
    assert dump(store) == before_projection
    assert preserved_records(store) == originals


@pytest.mark.parametrize("url", [
    "https://example.com/owa/?ItemID=SYNTHETIC",
    "https://outlook.office365.com.example.com/owa/?ItemID=SYNTHETIC",
    "https://outlook.office365.com/mail/?ItemID=SYNTHETIC",
    "https://outlook.office365.com/owa?ItemID=SYNTHETIC",
    "https://outlook.office365.com/owa/",
    "https://outlook.office365.com/owa/?ItemID=",
    "https://outlook.office365.com/owa/?ItemID=SYNTHETIC&token=secret",
    "https://person:secret@outlook.office365.com/owa/?ItemID=SYNTHETIC",
])
def test_attachment_receipt_rejects_nonoriginal_email_or_unsafe_urls(store, course, supplemental_setup, url):
    setup = supplemental_setup
    metadata = attachment_metadata(setup)
    metadata[setup["first"].id]["attachment_receipts"]["promo_video"][0]["url"] = url
    stage(store, course, metadata)
    with pytest.raises(ValueError):
        saved_delivery(store, setup["first"])


@pytest.mark.parametrize("filename", ["", "folder/report.pdf", "folder\\report.pdf",
    "bad\nreport.pdf", "bad\x00report.pdf", "x" * 201])
def test_attachment_receipt_rejects_unsafe_filenames(store, course, supplemental_setup, filename):
    setup = supplemental_setup
    metadata = attachment_metadata(setup)
    metadata[setup["first"].id]["attachment_receipts"]["reflection"][0]["filename"] = filename
    stage(store, course, metadata)
    with pytest.raises(ValueError):
        saved_delivery(store, setup["first"])


@pytest.mark.parametrize("role", ["presentation", "final_commit", "unknown"])
def test_attachment_receipt_role_keys_are_restricted(store, course, supplemental_setup, role):
    setup = supplemental_setup
    metadata = attachment_metadata(setup)
    receipts = metadata[setup["first"].id]["attachment_receipts"]
    receipts[role] = receipts.pop("reflection")
    stage(store, course, metadata)
    with pytest.raises(ValueError):
        saved_delivery(store, setup["first"])


def test_attachment_reference_forbids_extra_fields(store, course, supplemental_setup):
    setup = supplemental_setup
    metadata = attachment_metadata(setup)
    metadata[setup["first"].id]["attachment_receipts"]["reflection"][0]["extra"] = "not permitted"
    stage(store, course, metadata)
    with pytest.raises(ValueError):
        saved_delivery(store, setup["first"])


def test_email_attachment_reference_inherits_exact_owner_acl_and_is_not_on_ordinary_surfaces(settings, store, course, supplemental_setup):
    setup = supplemental_setup
    metadata = attachment_metadata(setup)
    stage(store, course, metadata)
    configured = replace(settings, final_delivery_owner_workspace_id=course.workspace_id,
                         final_delivery_owner_user_id=course.instructor_slack_ids[0])
    path = PREFIX + f"/api/instructor/projects/{setup['first'].id}/final-delivery"
    hidden_values = [value for refs in metadata[setup["first"].id]["attachment_receipts"].values()
                     for ref in refs for value in (ref["url"], ref["filename"])]
    outer = FastAPI()
    outer.mount(PREFIX, create_dashboard(configured, store))
    with TestClient(outer, base_url=ORIGIN) as client:
        assert client.get(path).status_code == 401
        seed_session(client, store, course.students[0].slack_id)
        assert client.get(path).status_code == 403
        assert all(value not in client.get(PREFIX + "/api/board").text for value in hidden_values)
        course.instructor_slack_ids.append("UOTHERINSTRUCTOR")
        store.save_course(course)
        seed_session(client, store, "UOTHERINSTRUCTOR")
        assert client.get(path).status_code == 403
        seed_session(client, store, course.instructor_slack_ids[0])
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["attachment_receipts"]["reflection"][0]["filename"] == "Synthetic Reflection.pdf"
        for route in ("/api/board", "/", "/assets/final-delivery.js", "/assets/course.js"):
            ordinary = client.get(PREFIX + route)
            assert ordinary.status_code == 200
            assert all(value not in ordinary.text for value in hidden_values)
