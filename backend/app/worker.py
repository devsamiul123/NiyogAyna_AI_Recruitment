import asyncio
import signal

import httpx

from app.core.config import get_settings
from app.core.logging import setup_logging
from app.db.session import SessionLocal, engine
from app.integrations.ai import Providers
from app.integrations.google_drive import GoogleDrive
from app.integrations.mail import Mailer
from app.integrations.publishing import PostingPlatforms
from app.shared.ai.worker import TextGenerationWorker
from app.shared.applications.worker import ApplicationWorker
from app.modules.cv_workspace.collection.drive_worker import DriveWorker
from app.modules.interviews.synthetic.worker import TranscriptGenerationWorker
from app.modules.cv_workspace.collection.worker import CVWorker
from app.modules.cv_workspace.workflow.worker import CVWorkflowWorker
from app.modules.admin.company_documents.worker import DocumentWorker
from app.modules.interviews.room.identity_retention import IdentityRetentionWorker
from app.modules.interviews.room.transcript_worker import TranscriptWorker
from app.modules.interviews.schedule.invitations.worker import InvitationWorker
from app.modules.analysis_reports.analysis.worker import AnalysisWorker
from app.modules.jobs.publishing.worker import PostingWorker
from app.modules.analysis_reports.batches.worker import InterviewReviewWorker
from app.modules.cv_workspace.screening.embeddings import Embeddings
from app.modules.cv_workspace.screening.worker import ScreeningWorker
from app.modules.jobs.feasibility.worker import FeasibilityEvidenceWorker


async def main():
    setup_logging("worker")
    settings = get_settings()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in [signal.SIGTERM, signal.SIGINT]:
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            pass
    try:
        with httpx.Client(timeout=30, follow_redirects=False) as drive_client:
            await run_workers(stop, settings, drive_client)
    finally:
        engine.dispose()


async def run_workers(stop, settings, drive_client):
    async with httpx.AsyncClient(timeout=httpx.Timeout(settings.ai_timeout_seconds, connect=10), follow_redirects=False) as client:
        await asyncio.gather(
            TextGenerationWorker(SessionLocal, Providers(client, settings, SessionLocal), settings).run(stop),
            DocumentWorker(SessionLocal).run(stop),
            TranscriptWorker(SessionLocal).run(stop),
            AnalysisWorker(SessionLocal, Providers(client, settings, SessionLocal), settings).run(stop),
            InterviewReviewWorker(SessionLocal).run(stop),
            CVWorkflowWorker(SessionLocal).run(stop),
            FeasibilityEvidenceWorker(SessionLocal, Providers(client, settings, SessionLocal)).run(stop),
            TranscriptGenerationWorker(SessionLocal, Providers(client, settings, SessionLocal)).run(stop),
            IdentityRetentionWorker(SessionLocal).run(stop),
            InvitationWorker(SessionLocal, Mailer(settings)).run(stop),
            PostingWorker(SessionLocal, PostingPlatforms(client, settings), settings).run(stop),
            ApplicationWorker(SessionLocal).run(stop),
            ScreeningWorker(SessionLocal, Embeddings(client, settings), Providers(client, settings, SessionLocal), settings).run(stop),
            CVWorker(SessionLocal, Providers(client, settings, SessionLocal), settings).run(stop),
            DriveWorker(SessionLocal, GoogleDrive(drive_client, settings)).run(stop),
        )

if __name__ == "__main__":
    asyncio.run(main())
