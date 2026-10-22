from importlib import import_module

def load_models():
    for module in ["auth", "jobs", "candidates", "interviews", "ai", "documents", "publishing", "applications", "cvs", "screening", "invitations", "post_interview", "assessments", "scheduling", "reviews", "admin"]:
        import_module(f"app.modules.{module}.models")
