import argparse
import asyncio
import json
import sys
from pathlib import Path
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.integrations.ai import Providers
from app.modules.cv_workspace.collection.profile import extract_profile


async def verify(model):
    sections = [{"location": "Page 1", "text": "Alex Example\nalex@example.com\nEducation: BSc Computer Science\nExperience: Python Developer at Example Company 2021-2024\nSkills: Python, SQL, Vue\nCertification: AWS Cloud Practitioner\nProject: Recruitment portal", "method": "text"}]
    settings = get_settings()
    async with httpx.AsyncClient(timeout=180) as client:
        async with asyncio.timeout(180):
            profile = await extract_profile(Providers(client, settings), "ollama", model, sections, 180)
    assert all(profile[key] for key in ["personal_info", "education", "experience", "skills", "certifications", "projects"])
    print(json.dumps({"result": "PASS", "model": model, "text_categories": {key: bool(value) for key, value in profile.items()}}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verify local Ollama profile extraction with synthetic CV evidence")
    parser.add_argument("--model", default="qwen2.5:3b")
    asyncio.run(verify(parser.parse_args().model))
