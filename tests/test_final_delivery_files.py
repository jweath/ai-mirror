from datetime import datetime, timezone

from ai_mirror.final_delivery import saved_delivery
from ai_mirror.slack_evidence import capture

AT = datetime(2026, 12, 2, 17, tzinfo=timezone.utc)
LANDING = 'https://example.slack.com/files/UFAKE/FDEMO'


def test_owner_file_share_retains_landing_metadata_only(store, course):
    student = course.students[0]
    project = course.project(student)
    assert capture(store, course, {
        'ts': str(AT.timestamp()), 'user': student.slack_id, 'subtype': 'file_share',
        'text': 'Final promo video', 'files': [{'permalink': LANDING, 'mimetype': 'video/mp4',
          'name': 'private-name.mp4', 'url_private': 'https://example.slack.com/download?token=PRIVATE',
          'content': 'PRIVATE_BODY'}]}, project.channel_id)
    source = store.entries(course.sprint)[0]['source']
    assert source['files'] == [{'permalink': LANDING, 'mimetype': 'video/mp4'}]
    assert 'PRIVATE' not in str(source) and 'private-name' not in str(source)
    assert saved_delivery(store, project)['links']['promo_video'] == [LANDING]


def test_file_share_does_not_accept_another_owner_or_unsafe_landing_link(store, course):
    student = course.students[0]
    project = course.project(student)
    message = {'ts': str(AT.timestamp()), 'user': 'USTRANGER', 'subtype': 'file_share',
               'text': 'Final promo video', 'files': [{'permalink': LANDING, 'mimetype': 'video/mp4'}]}
    assert not capture(store, course, message, project.channel_id)
    assert capture(store, course, {**message, 'user': student.slack_id, 'files': [
        {'permalink': 'https://user:secret@example.slack.com/private', 'mimetype': 'video/mp4'},
        {'permalink': 'https://[invalid', 'mimetype': 'video/mp4'},
        {'permalink': 'https://evil.example/private', 'mimetype': 'video/mp4'}]}, project.channel_id)
    assert store.entries(course.sprint)[0]['source']['files'] == []


def test_unlabeled_attachment_uses_only_its_bound_handoff_thread_context(store, course):
    student = course.students[0]
    project = course.project(student)
    ts = str(AT.timestamp())
    assert capture(store, course, {'ts': ts, 'user': student.slack_id, 'text': 'Final promo video'},
                   project.channel_id)
    assert capture(store, course, {'ts': str(AT.timestamp() + 1), 'thread_ts': ts,
                   'user': student.slack_id, 'subtype': 'file_share', 'text': '',
                   'files': [{'permalink': LANDING, 'mimetype': 'video/mp4'}]}, project.channel_id)
    assert saved_delivery(store, project)['links']['promo_video'] == [LANDING]
