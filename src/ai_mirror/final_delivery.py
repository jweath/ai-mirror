"""Read-only final-delivery links, separately supplied on an approved private mount.

No roster, submissions or source URLs belong in the repository or static assets.
An unset path is deliberately disconnected, not evidence of missing work.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import ROOT

FIELDS = ("final_commit", "presentation", "promo_video", "reflection")


class FinalDelivery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    final_commit: list[str] = Field(default_factory=list, max_length=12)
    presentation: list[str] = Field(default_factory=list, max_length=12)
    promo_video: list[str] = Field(default_factory=list, max_length=12)
    reflection: list[str] = Field(default_factory=list, max_length=12)

    @field_validator(*FIELDS, mode="before")
    @classmethod
    def link_list(cls, value):
        return [value] if isinstance(value, str) and value else [] if value == "" else value

    @field_validator(*FIELDS)
    @classmethod
    def safe_url(cls, values):
        for value in values:
            parts = urlsplit(value)
            if (len(value) > 2000 or parts.scheme != "https" or not parts.hostname
                    or parts.username or parts.password or any(char.isspace() for char in value)):
                raise ValueError("Use a plain HTTPS artifact URL")
            # Tokens and signed-download URLs are not durable submission references.
            if any(key in parts.query.lower() for key in ("token=", "signature=", "credential=", "key=")):
                raise ValueError("Use the original artifact page, not a credential-bearing download URL")
        return list(dict.fromkeys(values))


class Catalog(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    projects: dict[str, FinalDelivery]


class EmailAttachmentReference(BaseModel):
    """An original mailbox reference, explicitly separate from an artifact URL."""
    model_config = ConfigDict(extra="forbid")
    url: str
    filename: str = Field(min_length=1, max_length=200)

    @field_validator("url")
    @classmethod
    def native_outlook_message(cls, value):
        value = unescape(value)
        FinalDelivery(reflection=value)  # Keep the existing URL protections.
        parsed = urlsplit(value)
        query = parse_qs(parsed.query, keep_blank_values=True)
        if (parsed.hostname != 'outlook.office365.com' or parsed.path != '/owa/'
                or set(query) - {'ItemID', 'exvsurl', 'viewmodel'}
                or len(query.get('ItemID', [])) != 1 or not query['ItemID'][0]
                or query.get('exvsurl', ['1']) != ['1']
                or query.get('viewmodel', ['ReadMessageItem']) != ['ReadMessageItem']):
            raise ValueError("Use the original Outlook message link")
        return value

    @field_validator("filename")
    @classmethod
    def filename_only(cls, value):
        value = value.strip()
        if not value or value in {'.', '..'} or any(c in '/\\' or ord(c) < 32 for c in value):
            raise ValueError("Use only the recorded attachment filename")
        return value


class ReceiptDelivery(BaseModel):
    """Verified metadata in the existing course store, never a public catalog."""
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    course_id: str
    project_id: str
    links: FinalDelivery
    attachment_receipts: dict[Literal['promo_video', 'reflection'], list[EmailAttachmentReference]] = Field(
        default_factory=dict)
    receipt_sha256s: list[str] = Field(min_length=1, max_length=12)
    verified_at: datetime

    @field_validator("receipt_sha256s")
    @classmethod
    def receipt_hashes(cls, values):
        if any(not re.fullmatch(r'[0-9a-f]{64}', value) for value in values):
            raise ValueError("Use a verified receipt SHA-256")
        return list(dict.fromkeys(values))

    @field_validator("verified_at")
    @classmethod
    def verification_time(cls, value):
        if value.utcoffset() is None:
            raise ValueError("Receipt verification needs a timezone")
        return value

    @field_validator("attachment_receipts")
    @classmethod
    def bounded_references(cls, values):
        if any(len(items) > 4 for items in values.values()):
            raise ValueError("Too many attachment references")
        return values


def merge_receipt_delivery(store, course, project, result):
    """Append scoped verified metadata; read-only and separate from project pins."""
    value = store.get(f'final_delivery/{course.id}/{project.id}')
    if value is None:
        return result
    receipt = ReceiptDelivery.model_validate(value)
    if receipt.course_id != course.id or receipt.project_id != project.id:
        raise ValueError("Receipt metadata does not match this course and project")
    # Never replace the live projection or truncate its existing references.
    combined = FinalDelivery(**{
        key: list(dict.fromkeys(result['links'][key] + getattr(receipt.links, key)))
        for key in FIELDS
    }).model_dump()
    return {**result, 'status': 'saved_handoff_and_receipt_links', 'links': combined,
            'attachment_receipts': {key: [item.model_dump() for item in items]
                                    for key, items in receipt.attachment_receipts.items()},
            'receipt_sha256s': receipt.receipt_sha256s}


def read_delivery(catalog_path: str, project_id: str):
    empty = {key: [] for key in FIELDS}
    if not catalog_path:
        return {"status": "not_connected", "links": empty}
    path = Path(catalog_path)
    # Never permit the private catalog in the source tree or an assets directory.
    resolved = path.resolve()
    if not path.is_absolute() or resolved.is_relative_to(ROOT.resolve()):
        raise ValueError("Final-delivery catalog requires a separate private mount")
    if path.stat().st_size > 1_000_000:
        raise ValueError("Final-delivery catalog exceeds its read limit")
    catalog = Catalog.model_validate(json.loads(path.read_text(encoding="utf-8")))
    delivery = catalog.projects.get(project_id)
    return {"status": "cataloged_links" if delivery else "not_cataloged",
            "links": delivery.model_dump() if delivery else empty}


ROLE_WORDS = {
    "final_commit": re.compile(r"\b(?:commit|repository version|final version|final sha)\b", re.I),
    "presentation": re.compile(r"\b(?:presentation|readme)\b", re.I),
    "promo_video": re.compile(r"\b(?:video|promo|demo clip)\b", re.I),
    "reflection": re.compile(r"\breflection\b", re.I),
}
EXCLUDED = re.compile(r"\b(?:field[ _-]*guide|build[ _-]*journal|journal)\b", re.I)
NON_FINAL = re.compile(r"\b(?:progress|tutorial|example|draft|earlier|old|not (?:the )?final)\b", re.I)
FINAL_CONTEXT = re.compile(r"\b(?:final|handoff|submission|deliverables?)\b", re.I)
URLS = re.compile(r"https://[^\s<>|]+")


def file_role_hint(item):
    """Keep an explicit attachment category, never its filename or contents."""
    label = re.sub(r"[_-]+", " ", " ".join(
        str(item.get(key, ""))[:300] for key in ("name", "title")))
    if EXCLUDED.search(label) or NON_FINAL.search(label):
        return 'excluded'
    roles = [role for role in ("presentation", "reflection") if ROLE_WORDS[role].search(label)]
    return roles[0] if len(roles) == 1 else None


def _timestamp(value):
    try:
        return datetime.fromisoformat(value).astimezone(timezone.utc).timestamp()
    except (ValueError, TypeError, AttributeError):
        return 0


def extract_delivery_links(text):
    """Literal links only: no model, requests, downloads, or inferred artifact URLs."""
    found = {key: [] for key in FIELDS}
    # Slack labels can carry the explicit artifact category.
    def slack_label(match):
        url, label = match.groups()
        # Slack may abbreviate the visible GitHub URI with an ellipsis. Keep
        # the literal href; the display URI adds no separate submission label.
        github_display = (urlsplit(url).hostname == 'github.com'
                          and bool(re.fullmatch(r'(?:https://)?github\.com/[^\s]+', label, re.I)))
        return url if github_display or label in {url, url.removeprefix('https://')} else label + ' ' + url

    text = re.sub(r"<(https://[^>|]+)\|([^>]+)>", slack_label, unescape(text or ""))
    final_context = (bool(FINAL_CONTEXT.search(URLS.sub('', text)))
                     and not re.search(r'\bnot (?:the )?final\b', text, re.I))
    # A single bare exact-SHA reference is already a commit link. Do not
    # promote an unlabelled root/branch, narrative reference or competing SHAs.
    bare_reference = (not URLS.sub('', text).strip(' \t\r\n<>')
                      and len({m.group() for m in URLS.finditer(text)}) == 1)
    heading = None
    for chunk in re.split(r"[\r\n]+|\s+\|\s+|;\s+(?=(?:final|commit|readme|presentation|video|reflection)\b)",
                          text, flags=re.I):
        if EXCLUDED.search(chunk):
            heading = None
            continue
        matches = list(URLS.finditer(chunk))
        if not matches:
            roles = [role for role, pattern in ROLE_WORDS.items() if pattern.search(chunk)]
            # A short heading applies to the next line, never a long discussion.
            heading = (roles[0] if len(roles) == 1 and len(chunk.strip()) < 100
                       and not NON_FINAL.search(chunk) else None)
            continue
        last_end = 0
        for match in matches:
            url = match.group().rstrip('.,;*!]')
            while url.endswith(')') and url.count(')') > url.count('('):
                url = url[:-1]
            try:
                FinalDelivery(reflection=url)
            except ValueError:
                continue
            parts = urlsplit(url)
            before = chunk[last_end:match.start()]
            last_end = match.end()
            roles = [role for role, pattern in ROLE_WORDS.items() if pattern.search(before)]
            role = roles[0] if len(roles) == 1 else heading if not roles else None
            label_words = set(re.findall(r'[a-z]+', before.lower()))
            short_label = bool(roles) and len(before) < 100 and (before.rstrip().endswith(':') or label_words <= {
                'my', 'our', 'the', 'a', 'final', 'project', 'repository', 'exact', 'submitted', 'separate',
                'individual', 'human', 'written', 'short', 'promo', 'promotional', 'demo', 'video', 'presentation',
                'page', 'readme', 'reflection', 'commit', 'url', 'link',
            })
            exact_commit = (parts.hostname.lower() == 'github.com' and bool(re.search(
                r'/commit/[0-9a-f]{7,40}(?:/|$)', parts.path, re.I)))
            if NON_FINAL.search(before) or not (final_context or heading or short_label
                                               or (bare_reference and exact_commit)):
                continue
            host = parts.hostname.lower()
            if host == 'github.com' and re.search(r'/commit/[0-9a-f]{7,40}(?:/|$)', parts.path, re.I):
                role = 'final_commit'
            elif host == 'github.com' and (parts.fragment.lower() == 'readme'
                                          or re.search(r'/blob/[^/]+/(?:.*/)?readme(?:\.[^/]+)?$',
                                                       parts.path, re.I)):
                role = 'presentation'
            elif (host in {'youtu.be', 'youtube.com', 'www.youtube.com', 'vimeo.com', 'www.vimeo.com',
                           'loom.com', 'www.loom.com'} or re.search(r'\.(?:mp4|mov|webm)$', parts.path, re.I)):
                role = 'promo_video'
            # A repository/branch URL cannot stand in for the exact final commit.
            if role == 'final_commit' and not (host == 'github.com' and re.search(
                    r'/commit/[0-9a-f]{7,40}(?:/|$)', parts.path, re.I)):
                role = None
            if role and url not in found[role]:
                found[role].append(url)
                heading = role
    return found


def saved_delivery(store, project):
    """Owner-only projection of evidence already held by this course service.

    Does not collect Slack, invoke AI, change records, or create another catalog.
    Membership/channel binding is checked even though capture already checks it.
    """
    course = store.course()
    links = {key: [] for key in FIELDS}
    if not course or not any(p.id == project.id and p.channel_id == project.channel_id
                             for p in course.projects):
        return {"status": "not_cataloged", "links": links, "sources": []}
    owners = {s.id for s in course.students if s.project_id == project.id}
    by_owner = {key: {} for key in FIELDS}
    newest = {key: 0 for key in FIELDS}
    sources = []
    entries = []
    if owners:
        placeholders = ','.join('?' for _ in owners)
        with store.connect() as db:
            rows = db.execute(
                "SELECT * FROM entries WHERE sprint=? AND kind='project_update' AND private=0 "
                f"AND student_id IN ({placeholders}) AND json_extract(source,'$.channel')=?",
                [course.sprint, *sorted(owners), project.channel_id]).fetchall()
        entries = sorted([{**dict(row), 'source': json.loads(row['source'])} for row in rows],
                         key=lambda row: _timestamp(row.get('created_at')))
    thread_text = {entry.get('source', {}).get('ts'): entry.get('text', '') for entry in entries
                   if entry.get('kind') == 'project_update' and not entry.get('private')
                   and entry.get('student_id') in owners
                   and entry.get('source', {}).get('channel') == project.channel_id}
    for entry in entries:
        source = entry.get('source') or {}
        if (entry.get('kind') != 'project_update' or entry.get('private')
                or entry.get('sprint', course.sprint) != course.sprint or entry.get('student_id') not in owners
                or source.get('channel') != project.channel_id
                or _timestamp(entry.get('created_at')) < _timestamp('2026-11-18T00:00:00+00:00')):
            continue
        extracted = extract_delivery_links(entry.get('text', ''))
        text = entry.get('text', '')
        if not text.strip() and source.get('thread_ts'):
            text = thread_text.get(source['thread_ts'], '')
        labels = [role for role, pattern in ROLE_WORDS.items() if pattern.search(URLS.sub('', text))]
        file_context = (bool(FINAL_CONTEXT.search(URLS.sub('', text))) or len(labels) == 1)
        if not EXCLUDED.search(text) and not NON_FINAL.search(text):
            for file in source.get('files', [])[:12]:
                hint = file.get('role_hint')
                if hint == 'excluded':
                    continue
                if hint not in {'presentation', 'reflection'}:
                    hint = None
                if not (file_context or hint):
                    continue
                url = file.get('permalink', '')
                try:
                    FinalDelivery(reflection=url)
                except (ValueError, TypeError):
                    continue
                role = ('promo_video' if str(file.get('mimetype', '')).startswith('video/')
                        else hint or (labels[0] if len(labels) == 1 else None))
                if url and role and role != 'final_commit' and url not in extracted[role]:
                    extracted[role].append(url)
        used = False
        for role, values in extracted.items():
            if values:
                by_owner[role][entry['student_id']] = values
                newest[role] = _timestamp(entry.get('created_at'))
                used = True
        if used and source.get('url'):
            try:
                FinalDelivery(reflection=source['url'])
                sources.append(source['url'])
            except ValueError:
                pass
    for role in FIELDS:
        links[role] = list(dict.fromkeys(url for values in by_owner[role].values() for url in values))
    # Reuse the already saved instructor final-package pin; preserve its provenance
    # and newer channel revisions. Student-shared goals are not an instructor catalog.
    pin_record = store.get(f'pin/{course.sprint}/{project.id}', {})
    pin = pin_record.get('pin') or {}
    if not pin.get('shared') and pin.get('source_kind') == 'instructor_note':
        extracted = extract_delivery_links('\n'.join(str(pin.get(key, ''))
                                                    for key in ('goal', 'next_test', 'commitment')))
        for role, values in extracted.items():
            if not values:
                continue
            if role == 'reflection':
                links[role] = list(dict.fromkeys(values + links[role]))
            elif _timestamp(pin_record.get('updated_at')) >= newest[role]:
                links[role] = values
        if any(extracted.values()) and pin.get('source_url'):
            try:
                FinalDelivery(reflection=pin['source_url'])
                sources.append(pin['source_url'])
            except ValueError:
                pass
    links = FinalDelivery(**links).model_dump()
    return merge_receipt_delivery(store, course, project, {
        'status': 'saved_handoff_links' if any(links.values()) else 'not_cataloged',
        'links': links, 'sources': list(dict.fromkeys(sources))[-20:]})
