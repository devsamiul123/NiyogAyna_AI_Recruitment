from html import escape
import re
from fastapi import HTTPException
from sqlalchemy import select
from app.core.config import get_settings
from app.core.links import application_origin
from app.modules.jobs.service import check_version, ensure_idle
from app.modules.jobs.schemas import ScoreWeights
from app.modules.jobs.publishing.models import JobPosting, PostingCleanup

ACTIVE = {"queued", "running", "retry_wait"}


def public_base(settings):
    return application_origin(settings)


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
    default_origin = public_base(settings)
    if job.application_base_url:
        settings = settings.model_copy(update={"application_base_url": job.application_base_url})
    link = public_base(settings) + "/apply?job=" + str(job.id)
    form = job.google_form_url
    title = " ".join(job.title.split())
    if platform == "bluesky":
        links = link + ("\n" + form if form else "")
        available = 300 - len(links) - 2
        if available < 1:
            raise HTTPException(422, "Application URL is too long for a Bluesky post")
        if len(title) > available:
            title = title[:available - 1].rstrip() + "…"
        text = title + "\n\n" + links
    else:
        text = title + "\n\n" + job.description + "\n\n" + link + ("\nGoogle Form: " + form if form else "")
    return {"platform": platform, "title": title, "text": text, "application_url": link,
            "google_form_url": form, "application_base_url": job.application_base_url, "effective_origin": public_base(settings),
            "default_origin": default_origin,
            "version": job.current_version, "configured": configuration(settings, platform),
            "character_count": len(text), "character_limit": 300 if platform == "bluesky" else None}


def blogger_content(body, link, form=None):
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
    if form:
        rendered.append('<p><a href="' + escape(form, quote=True) + '">Google Form: ' + escape(form) + "</a></p>")
    return "\n".join(rendered)


def posting_read(post, job):
    return {key: getattr(post, key) for key in ["id", "platform", "version", "status", "attempts", "max_attempts", "post_url",
                                               "error_message", "created_at", "next_retry_at"]} | {"outdated": post.version != job.current_version}


def schedule_posting_cleanup(db, job_ids):
    for post in db.scalars(select(JobPosting).where(JobPosting.job_id.in_(job_ids), JobPosting.remote_sent.is_(True))):
        if not db.scalar(select(PostingCleanup.id).where(PostingCleanup.posting_key == post.id.hex)):
            db.add(PostingCleanup(platform=post.platform, destination=post.destination, service_url=post.service_url,
                                  posting_key=post.id.hex))
