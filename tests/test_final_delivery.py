import json
from dataclasses import replace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_dashboard import ORIGIN, PREFIX, seed_session

from ai_mirror.dashboard import create_dashboard
from ai_mirror.final_delivery import FinalDelivery, read_delivery


@pytest.fixture
def delivery_dashboard(settings, store, course, tmp_path):
    path = tmp_path / "private-catalog.json"
    project_id = course.projects[0].id
    links = {"final_commit": "https://example.com/commit/abc123",
             "presentation": "https://example.com/README", "promo_video": "https://example.com/promo",
             "reflection": "https://example.com/private-reflection"}
    path.write_text(json.dumps({"schema_version": 1, "projects": {project_id: links}}))
    configured = replace(settings, final_delivery_catalog_path=str(path),
                         final_delivery_owner_workspace_id=course.workspace_id,
                         final_delivery_owner_user_id=course.instructor_slack_ids[0])
    outer = FastAPI()
    outer.mount(PREFIX, create_dashboard(configured, store))
    with TestClient(outer, base_url=ORIGIN, follow_redirects=False) as client:
        yield client, configured, project_id, links


def test_catalog_is_disconnected_by_default_and_never_means_missing_work():
    assert read_delivery("", "any-project") == {"status": "not_connected", "links": {
        "final_commit": [], "presentation": [], "promo_video": [], "reflection": []}}


def test_both_route_and_api_require_exact_owner(delivery_dashboard, store, course):
    client, _, project_id, links = delivery_dashboard
    routes = ["/instructor/final-projects", f"/api/instructor/projects/{project_id}/final-delivery"]
    for route in routes:
        assert client.get(PREFIX + route).status_code == 401
    seed_session(client, store, course.students[0].slack_id)
    for route in routes:
        response = client.get(PREFIX + route)
        assert response.status_code == 403
        assert links["reflection"] not in response.text
    # A second otherwise authorized instructor is not this collection's owner.
    course.instructor_slack_ids.append("UOTHERINSTRUCTOR")
    store.save_course(course)
    seed_session(client, store, "UOTHERINSTRUCTOR")
    for route in routes:
        assert client.get(PREFIX + route).status_code == 403
    seed_session(client, store, course.instructor_slack_ids[0])
    page = client.get(PREFIX + routes[0])
    assert page.status_code == 200 and 'id="project-final-delivery"' in page.text
    assert "private-reflection" not in page.text
    response = client.get(PREFIX + routes[1])
    assert response.status_code == 200
    assert response.json()["links"] == {key: [value] for key, value in links.items()}
    assert response.headers["cache-control"] == "no-store"
    # The ordinary board projection never includes final-submission URLs, even for the owner.
    assert "private-reflection" not in client.get(PREFIX + "/api/board").text
    assert client.get(PREFIX + "/api/instructor/projects/unknown/final-delivery").status_code == 404


def test_owner_binding_fails_closed_for_wrong_workspace(delivery_dashboard, store, course):
    client, _, project_id, _ = delivery_dashboard
    seed_session(client, store, course.instructor_slack_ids[0])
    course.workspace_id = "TOTHER"
    store.save_course(course)
    assert client.get(PREFIX + f"/api/instructor/projects/{project_id}/final-delivery").status_code == 403


def test_disabled_binding_and_legacy_admin_cannot_read_catalog(settings, store, course):
    outer = FastAPI()
    outer.mount(PREFIX, create_dashboard(settings, store))
    with TestClient(outer, base_url=ORIGIN) as client:
        seed_session(client, store, course.instructor_slack_ids[0])
        response = client.get(PREFIX + f"/api/instructor/projects/{course.projects[0].id}/final-delivery")
        assert response.status_code == 503
    configured = replace(settings, final_delivery_owner_workspace_id=course.workspace_id,
                         final_delivery_owner_user_id=course.instructor_slack_ids[0])
    outer = FastAPI()
    outer.mount(PREFIX, create_dashboard(configured, store))
    with TestClient(outer, base_url=ORIGIN) as client:
        client.post(PREFIX + "/api/admin-session", headers={"Origin": ORIGIN,
                    "Authorization": "Bearer " + settings.admin_token})
        assert client.get(PREFIX + f"/api/instructor/projects/{course.projects[0].id}/final-delivery").status_code == 403


def test_uncataloged_is_distinct_from_missing_and_invalid_catalog_is_generic(delivery_dashboard, store, course):
    client, configured, project_id, _ = delivery_dashboard
    seed_session(client, store, course.instructor_slack_ids[0])
    from pathlib import Path
    path = Path(configured.final_delivery_catalog_path)
    path.write_text(json.dumps({"schema_version": 1, "projects": {}}))
    response = client.get(PREFIX + f"/api/instructor/projects/{project_id}/final-delivery")
    assert response.json()["status"] == "not_cataloged"
    path.write_text("BROKEN_PRIVATE_CONTENT")
    response = client.get(PREFIX + f"/api/instructor/projects/{project_id}/final-delivery")
    assert response.status_code == 503
    assert "BROKEN_PRIVATE_CONTENT" not in response.text and str(path) not in response.text


@pytest.mark.parametrize("url", ["http://example.com", "javascript:alert(1)", "https://user:secret@example.com",
                                 "https://example.com/file?token=secret", "https://example.com/\nsecret"])
def test_unsafe_artifact_urls_are_rejected(url):
    with pytest.raises(ValueError):
        FinalDelivery(reflection=url)


def test_catalog_cannot_be_bundled_with_application_source():
    from ai_mirror.config import ROOT
    with pytest.raises(ValueError):
        read_delivery(str(ROOT / "web/private.json"), "any-project")


def test_shared_project_can_retain_multiple_individual_reflections_without_duplicates():
    delivery = FinalDelivery(reflection=["https://example.com/one", "https://example.com/two",
                                        "https://example.com/one"])
    assert delivery.reflection == ["https://example.com/one", "https://example.com/two"]


def test_owner_api_projects_existing_handoff_without_external_catalog(settings, store, course):
    student = course.students[0]
    project = course.project(student)
    commit = 'https://github.com/example/garden/commit/abcdef1234567890'
    store.add_entry('final-handoff', student.id, course.sprint, 'project_update',
                    'Final repository commit: ' + commit,
                    {'channel': project.channel_id, 'url': 'https://example.slack.com/archives/CFICTION/p1'})
    with store.connect() as db:
        db.execute("UPDATE entries SET created_at=? WHERE id='final-handoff'", ('2026-12-02T17:00:00+00:00',))
    configured = replace(settings, final_delivery_owner_workspace_id=course.workspace_id,
                         final_delivery_owner_user_id=course.instructor_slack_ids[0])
    outer = FastAPI()
    outer.mount(PREFIX, create_dashboard(configured, store))
    with TestClient(outer, base_url=ORIGIN) as client:
        path = PREFIX + f'/api/instructor/projects/{project.id}/final-delivery'
        seed_session(client, store, course.instructor_slack_ids[0])
        response = client.get(path)
        assert response.status_code == 200
        assert response.json()['links']['final_commit'] == [commit]
        assert response.headers['cache-control'] == 'no-store'
        seed_session(client, store, student.slack_id)
        assert client.get(path).status_code == 403
        assert commit not in client.get(PREFIX + '/api/board').text
