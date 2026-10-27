from importlib import import_module

def load_models():
    for module in (
        "shared.auth", "shared.ai", "shared.applications", "shared.processing", "shared.scheduling",
        "modules.jobs", "modules.jobs.publishing", "modules.jobs.feasibility", "modules.jobs.workspace", "modules.candidates", "modules.interviews",
        "modules.interviews.schedule.invitations", "modules.interviews.synthetic",
        "modules.admin.company_documents", "modules.cv_workspace.collection", "modules.cv_workspace.screening", "modules.cv_workspace.workflow",
        "modules.analysis_reports.analysis", "modules.analysis_reports.assessments", "modules.analysis_reports.batches",
    ):
        import_module(f"app.{module}.models")
