import io
from datetime import datetime, timezone
import json
import random
import secrets
import re
from pathlib import Path
from uuid import UUID, uuid4
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile
from fastapi import HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from app.integrations.mail import mailbox
from app.modules.applications.models import ApplicationCV
from app.modules.applications.service import cv_path, cv_read
from app.modules.cvs.storage import MAX_JOB_FILES, TYPES, store_cv

CATEGORIES = ["personal_info", "skills", "education", "experience", "projects", "certifications", "extracurricular", "others"]


class SyntheticRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    count: int = Field(default=12, ge=1, le=50, strict=True)
    file_type: str = Field(default="pdf", pattern="^(pdf|docx)$")
    matched_percent: int = Field(default=40, ge=0, le=100, strict=True)
    close_percent: int = Field(default=40, ge=0, le=100, strict=True)
    scanned_percent: int = Field(default=0, ge=0, le=100, strict=True)
    min_years: int = Field(default=0, ge=0, le=40, strict=True)
    max_years: int = Field(default=8, ge=0, le=40, strict=True)
    relevant_skills: str = Field(default="", max_length=1500)
    unrelated_role: str = Field(default="Bakery assistant", min_length=1, max_length=120)
    unrelated_skills: str = Field(default="Baking, food preparation, inventory, customer service", min_length=1, max_length=1500)
    notes: str = Field(default="", max_length=2000)
    email: str = Field(default="", max_length=320)
    sections: list[str] = Field(default=CATEGORIES, min_length=1, max_length=8)
    create_accounts: bool = False
    seed: int = Field(default=42, ge=0, le=2147483647, strict=True)

    @field_validator("email")
    @classmethod
    def shared_email(cls, value):
        value = value.strip()
        return mailbox(value) if value else ""

    @model_validator(mode="after")
    def validate_settings(self):
        if self.matched_percent + self.close_percent > 100:
            raise ValueError("Matching and close percentages must total 100 or less")
        if self.min_years > self.max_years:
            raise ValueError("Minimum experience cannot exceed maximum experience")
        if len(set(self.sections)) != len(self.sections) or any(section not in CATEGORIES for section in self.sections):
            raise ValueError("Choose unique supported CV sections")
        return self


def distribution(settings):
    percentages = [settings.matched_percent, settings.close_percent, 100 - settings.matched_percent - settings.close_percent]
    values = [settings.count * value / 100 for value in percentages]
    counts = [int(value) for value in values]
    for index in sorted(range(3), key=lambda index: values[index] - counts[index], reverse=True)[:settings.count - sum(counts)]:
        counts[index] += 1
    return dict(zip(["matching", "close", "unrelated"], counts))


def job_skills(job, settings):
    if settings.relevant_skills.strip():
        return [value.strip() for value in re.split(r"[,;\n]", settings.relevant_skills) if value.strip()][:30]
    common = {"the", "and", "with", "for", "are", "our", "you", "will", "have", "this", "that", "from", "your", "job", "work", "role", "must", "should", "experience", "required"}
    words = re.findall(r"[\w][\w+#./-]{2,30}", job.description or job.title)
    return list(dict.fromkeys(word for word in words if word.lower() not in common))[:16] or [job.title]


def contents(job, settings, label, index, rng):
    skills = job_skills(job, settings)
    if label == "close":
        skills = skills[:max(1, len(skills) // 2)]
    if label == "unrelated":
        skills = [value.strip() for value in settings.unrelated_skills.split(",") if value.strip()]
    role = settings.unrelated_role if label == "unrelated" else ("Junior " if label == "close" else "") + job.title
    years = rng.randint(settings.min_years, settings.max_years)
    if label == "close":
        years = min(years, 2)
    focus = ", ".join(skills)
    name = rng.choice(["Alex", "Taylor", "Robin", "Morgan", "Casey"]) + f" Test Applicant {index:03d}"
    email = settings.email or f"synthetic-{settings.seed}-{index}@example.invalid"
    fields = {
        "personal_info": f"{name}. Email: {email}. Phone: TEST-{index:06d}. Address: Fictional Test District.",
        "skills": focus,
        "education": "Certificate in Culinary Arts, Fictional Training College, 2022." if label == "unrelated" else "Bachelor degree, Fictional Test University, 2020. Coursework related to " + ", ".join(skills[:3]) + ".",
        "experience": f"{role} at Fictional Demo Company {rng.randint(1, 9)}. {years} years of experience. Responsibilities included {focus}.",
        "projects": f"Demo project {index}: practiced {', '.join(skills[:4])} in a fictional training assignment.",
        "certifications": "Fictional training certificate in " + skills[0] + ".",
        "extracurricular": rng.choice(["Volunteer at a fictional community event.", "Member of a fictional student club.", "Organized a fictional peer learning group."]),
        "others": "Available for a fictional test interview. " + settings.notes.strip(),
    }
    rows = [("SYNTHETIC TEST CV", "Fictional data generated for software testing only.")]
    rows.extend((key.replace("_", " ").title(), fields[key]) for key in settings.sections)
    if settings.email and "personal_info" not in settings.sections:
        rows.append(("Contact", f"Email: {email}"))
    if settings.notes.strip() and "others" not in settings.sections:
        rows.append(("Test notes", settings.notes.strip()))
    return rows


def render_pdf(rows):
    import reportlab
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    font = "CVSynthetic"
    if font not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(font, str(Path(reportlab.__file__).parent / "fonts" / "Vera.ttf")))
    output = io.BytesIO()
    body = ParagraphStyle("CVBody", fontName=font, fontSize=10, leading=15, textColor=colors.HexColor("#334155"))
    heading = ParagraphStyle("CVHeading", parent=body, fontSize=12, leading=18, spaceBefore=12, spaceAfter=5, textColor=colors.HexColor("#0f172a"))
    story = []
    for title, text in rows:
        story.extend([Paragraph(escape(title), heading), Paragraph(escape(text).replace("\n", "<br/>"), body), Spacer(1, 4)])
    SimpleDocTemplate(output, title="Synthetic test CV", author="NiyogAyna test generator", leftMargin=48, rightMargin=48, topMargin=36, bottomMargin=36).build(story)
    return output.getvalue()


def images_from_pdf(data):
    import pypdfium2 as pdfium
    document = pdfium.PdfDocument(data)
    images = []
    try:
        for page in document:
            bitmap = page.render(scale=2)
            images.append(bitmap.to_pil().convert("RGB"))
            bitmap.close()
            page.close()
    finally:
        document.close()
    return images


def render_docx(rows, images=None):
    output = io.BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        body, relationships, content_images = [], [], ""
        if images:
            content_images = '<Default Extension="png" ContentType="image/png"/>'
            for index, image in enumerate(images, 1):
                image_data = io.BytesIO()
                image.save(image_data, "PNG")
                archive.writestr(f"word/media/image{index}.png", image_data.getvalue())
                relationships.append(f'<Relationship Id="rId{index}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image{index}.png"/>')
                height = round(5486400 * image.height / image.width)
                body.append(f'<w:p><w:r><w:drawing><wp:inline><wp:extent cx="5486400" cy="{height}"/><wp:docPr id="{index}" name="Synthetic CV page"/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="{index}" name="CV"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="rId{index}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="5486400" cy="{height}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')
        else:
            for heading, text in rows:
                body.append('<w:p><w:pPr><w:spacing w:before="200" w:after="80"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="24"/></w:rPr><w:t>' + escape(heading) + '</w:t></w:r></w:p>')
                body.append('<w:p><w:r><w:t xml:space="preserve">' + escape(text) + '</w:t></w:r></w:p>')
        archive.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>' + content_images + '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        archive.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        archive.writestr("word/_rels/document.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + ''.join(relationships) + '</Relationships>')
        archive.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><w:body>' + ''.join(body) + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="720" w:right="720" w:bottom="720" w:left="720"/></w:sectPr></w:body></w:document>')
    return output.getvalue()


def generate(db, job, user, settings):
    count = db.scalar(select(func.count()).select_from(ApplicationCV).where(ApplicationCV.job_id == job.id))
    if count + settings.count > MAX_JOB_FILES:
        raise HTTPException(409, "This generation would exceed the 1,000 CV limit for this job")
    mix, rng, set_id, paths, files = distribution(settings), random.Random(settings.seed), uuid4(), [], []
    credentials = []
    labels = [label for label, number in mix.items() for _ in range(number)]
    rng.shuffle(labels)
    scanned = set(rng.sample(range(settings.count), round(settings.count * settings.scanned_percent / 100)))
    try:
        for index, label in enumerate(labels):
            rows = contents(job, settings, label, index + 1, rng)
            images = images_from_pdf(render_pdf(rows)) if index in scanned else None
            try:
                if settings.file_type == "docx":
                    data = render_docx(rows, images)
                elif images:
                    output = io.BytesIO()
                    images[0].save(output, "PDF", save_all=True, append_images=images[1:], resolution=144)
                    data = output.getvalue()
                else:
                    data = render_pdf(rows)
            finally:
                for image in images or []:
                    image.close()
            filename = f"synthetic-{str(set_id)[:8]}-{index + 1:03d}.{settings.file_type}"
            values = store_cv(UploadFile(io.BytesIO(data), filename=filename, headers={"content-type": TYPES[settings.file_type]}))
            paths.append(cv_path(values["id"], settings.file_type))
            cv = ApplicationCV(**values, job_id=job.id, import_hash=values["content_hash"], uploaded_by=user.id, source="synthetic",
                               synthetic_details={"set_id": str(set_id), "seed": settings.seed, "intended_match": label, "image_based": index in scanned, "job_version": job.current_version})
            if settings.create_accounts:
                from app.modules.auth.models import User
                from app.modules.auth.security import hash_password
                from app.modules.candidates.models import Candidate
                from app.modules.applications.models import JobApplication
                username = f"dummy-{set_id.hex}-{index + 1}@example.invalid"
                password = secrets.token_urlsafe(16)
                name = f"Dummy Applicant {index + 1:03d}"
                account = User(email=username, full_name=name, role="candidate", password_hash=hash_password(password))
                db.add(account)
                db.flush()
                candidate = Candidate(job_id=job.id, user_id=account.id, full_name=name, email=username)
                db.add(candidate)
                db.flush()
                application = JobApplication(job_id=job.id, user_id=account.id, candidate_id=candidate.id, job_version=job.current_version, status="submitted", submitted_at=datetime.now(timezone.utc))
                db.add(application)
                db.flush()
                cv.application_id = application.id
                credentials.append({"cv_id": str(cv.id), "username": username, "password": password})
            db.add(cv)
            db.flush()
            files.append(cv_read(cv))
        db.commit()
    except Exception:
        db.rollback()
        for path in paths:
            path.unlink(missing_ok=True)
        raise
    return {"set_id": set_id, "stored": len(files), "distribution": mix, "image_based": len(scanned), "files": files, "credentials": credentials}


def download_set(db, job_id, set_id):
    cvs = db.scalars(select(ApplicationCV).where(ApplicationCV.job_id == job_id, ApplicationCV.source == "synthetic",
                     ApplicationCV.synthetic_details["set_id"].as_string() == str(set_id)).order_by(ApplicationCV.filename).limit(50)).all()
    if not cvs:
        raise HTTPException(404, "Synthetic CV set not found")
    output = io.BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        manifest = []
        for cv in cvs:
            path = cv_path(cv.id, cv.file_type)
            if not path.is_file():
                raise HTTPException(404, "A synthetic CV file is unavailable")
            archive.write(path, cv.filename)
            manifest.append({"filename": cv.filename, **cv.synthetic_details})
        archive.writestr("test-manifest.json", json.dumps(manifest, indent=2))
    return output.getvalue()


class DummyTranscriptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cv_ids: list[UUID] = Field(min_length=1, max_length=50)
    questions: int = Field(default=6, ge=2, le=12)


def dummy_scored(db, job):
    from app.modules.screening.service import ranking
    return [row for row in ranking(db, job)["candidates"] if row["source"] == "synthetic" and not row["stale"]]


def generate_transcripts(db, job, settings):
    from datetime import datetime, timedelta, timezone
    from app.modules.applications.models import JobApplication
    from app.modules.interviews.models import Interview, InterviewAudioChunk
    from app.modules.screening.analysis import scoring_sections
    if len(set(settings.cv_ids)) != len(settings.cv_ids):
        raise HTTPException(422, "Choose unique CVs")
    eligible = {row["cv_id"]: row for row in dummy_scored(db, job)}
    if any(cv_id not in eligible for cv_id in settings.cv_ids):
        raise HTTPException(409, "Choose current scored dummy applications only")
    rows = []
    for cv_id in settings.cv_ids:
        cv = db.get(ApplicationCV, cv_id)
        application = db.get(JobApplication, cv.application_id) if cv.application_id else None
        if not application:
            raise HTTPException(409, "This dummy CV needs a linked candidate account; generate it with accounts enabled")
        existing = db.scalar(select(Interview).where(Interview.cv_id == cv.id, Interview.synthetic.is_(True)))
        if existing:
            rows.append({"id": str(existing.id), "cv_id": str(cv.id), "existing": True})
            continue
        start = datetime.now(timezone.utc) - timedelta(minutes=settings.questions * 2)
        interview = Interview(job_id=job.id, candidate_id=application.candidate_id, candidate_user_id=application.user_id, cv_id=cv.id, scheduled_at=start, started_at=start, ended_at=start + timedelta(minutes=settings.questions * 2), interviewer_joined_at=start, candidate_joined_at=start, status="completed", synthetic=True)
        db.add(interview)
        db.flush()
        sections = scoring_sections(cv.sections or [], cv.screening_contact or {}, cv.profile)
        fallback = "This fictional applicant has no additional job-related example in the generated CV."
        for index in range(settings.questions):
            section = sections[index % len(sections)] if sections else {"text": fallback}
            question = f"For the {job.title} role, explain your experience related to example {index + 1}."
            answer = "This is a fictional interview answer based on my test CV: " + section["text"][:1800]
            for speaker, text, offset in [("interviewer", question, index * 120000), ("candidate", answer, index * 120000 + 15000)]:
                db.add(InterviewAudioChunk(interview_id=interview.id, speaker=speaker, client_id=uuid4(), offset_ms=offset, duration_ms=10000, status="ready", result=[{"text": text, "start_ms": 0, "end_ms": 10000}], audio=None, transcription_provider="local"))
        rows.append({"id": str(interview.id), "cv_id": str(cv.id), "existing": False})
    db.commit()
    return {"interviews": rows}
