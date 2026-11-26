from adapters.base import BookingSiteAdapter
from adapters.reference_adapter import ReferenceAdapter
from config import Target
from exceptions import ConfigError


def create_adapter(target: Target) -> BookingSiteAdapter:
    if target.provider == "reference":
        return ReferenceAdapter(target.url)
    raise ConfigError(
        f"{target.provider} has no verified access route or adapter. Use the loopback reference target."
    )
