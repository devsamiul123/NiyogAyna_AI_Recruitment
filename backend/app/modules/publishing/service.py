from html import escape
import re
from urllib.parse import urlsplit
from fastapi import HTTPException
from sqlalchemy import select
from app.core.config import get_settings
from app.modules.jobs.service import check_version, ensure_idle
from app.modules.jobs.schemas import ScoreWeights
from app.modules.publishing.models import JobPosting, PostingCleanup

ACTIVE = {"queued", "running", "retry_wait"}


def public_base(settings):
    base = settings.application_base_url.rstrip("/")
    parsed = urlsplit(base)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise HTTPException(503, "Configure a valid canonical APPLICATION_BASE_URL")
    if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise HTTPException(503, "Public application links require HTTPS")
    if parsed.path or len(base) > 200:
        raise HTTPException(503, "APPLICATION_BASE_URL must be an origin up to 200 characters")
    return base


def approved(job, version, db):
    check_version(job, version)
    ensure_idle(db, job)
    if not job.description.strip() or job.approved_version != version or not job.score_weights:
        raise HTTPException(409, "Approve the current saved JD with valid weights first")
    ScoreWeights.model_validate(job.score_weights)


def configuration(settings, platform):
    if platform == "bluesky":
        return bool(settings.bluesky_identifier and settings.bluesky_app_password.get_secret_value())
    return bool(settings.blogger_blog_id and settings.blogger_client_id and settings.blogger_client_secret.get_secret_value()
                and settings.blogger_refresh_token.get_secret_value())


def preview(job, platform, settings=None):
    settings = settings or get_settings()
    link = public_base(settings) + "/apply?job=" + str(job.id)
    title = " ".join(job.title.split())
    if platform == "bluesky":
        available = 300 - len(link) - 2
        if available < 1:
            raise HTTPException(422, "Application URL is too long for a Bluesky post")
        if len(title) > available:
            title = title[:available - 1].rstrip() + "…"
        text = title + "\n\n" + link
    else:
        text = title + "\n\n" + job.description + "\n\n" + link
    return {"platform": platform, "title": title, "text": text, "application_url": link,
            "version": job.current_version, "configured": configuration(settings, platform),
            "character_count": len(text), "character_limit": 300 if platform == "bluesky" else None}


def blogger_content(body, link):
    rendered = []
    for line in body.splitlines():
        value = escape(line)
        value = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", value)
        heading = re.match(r"^(#{1,6})\s+(.+)$", value)
        if heading:
            level = len(heading[1])
            rendered.append(f"<h{level}>{heading[2]}</h{level}>")
        elif value.startswith(("- ", "* ")):
            rendered.append("<ul><li>" + value[2:] + "</li></ul>")
        elif value:
            rendered.append("<p>" + value + "</p>")
    rendered.append('<p><a href="' + escape(link, quote=True) + '">Apply: ' + escape(link) + "</a></p>")
    return "\n".join(rendered)


def posting_read(post, job):
    return {key: getattr(post, key) for key in ["id", "platform", "version", "status", "attempts", "max_attempts", "post_url",
                                               "error_message", "created_at", "next_retry_at"]} | {"outdated": post.version != job.current_version}


def schedule_posting_cleanup(db, job_ids):
    for post in db.scalars(select(JobPosting).where(JobPosting.job_id.in_(job_ids), JobPosting.remote_sent.is_(True))):
        if not db.scalar(select(PostingCleanup.id).where(PostingCleanup.posting_key == post.id.hex)):
            db.add(PostingCleanup(platform=post.platform, destination=post.destination, service_url=post.service_url,
                                  posting_key=post.id.hex))
