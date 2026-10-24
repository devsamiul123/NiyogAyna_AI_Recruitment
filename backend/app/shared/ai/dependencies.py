from typing import Annotated
from fastapi import Depends
from app.integrations.ai import Providers, get_providers

ProviderClient = Annotated[Providers, Depends(get_providers)]
