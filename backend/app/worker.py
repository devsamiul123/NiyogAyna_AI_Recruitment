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
from app.modules.ai.worker import Worker
from app.modules.applications.worker import ApplicationWorker
from app.modules.cvs.drive_worker import DriveWorker
from app.modules.cvs.transcript_generation_worker import TranscriptGenerationWorker
from app.modules.cvs.worker import CVWorker
from app.modules.cvs.workflow_worker import CVWorkflowWorker
from app.modules.documents.worker import DocumentWorker
from app.modules.interviews.identity_retention import IdentityRetentionWorker
from app.modules.interviews.transcript_worker import TranscriptWorker
from app.modules.invitations.worker import InvitationWorker
from app.modules.post_interview.worker import AnalysisWorker
from app.modules.publishing.worker import PostingWorker
from app.modules.reviews.worker import ReviewWorker
from app.modules.screening.embeddings import Embeddings
from app.modules.screening.worker import ScreeningWorker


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
            Worker(SessionLocal, Providers(client, settings, SessionLocal), settings).run(stop),
            DocumentWorker(SessionLocal).run(stop),
            TranscriptWorker(SessionLocal).run(stop),
            AnalysisWorker(SessionLocal, Providers(client, settings, SessionLocal), settings).run(stop),
            ReviewWorker(SessionLocal).run(stop),
            CVWorkflowWorker(SessionLocal).run(stop),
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
