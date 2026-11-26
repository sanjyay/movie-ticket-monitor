from adapters.base import BookingSiteAdapter
from adapters.district import DistrictAdapter
from adapters.reference_adapter import ReferenceAdapter
from config import Target
from exceptions import ConfigError


def create_adapter(target: Target) -> BookingSiteAdapter | DistrictAdapter:
    if target.provider == "reference":
        return ReferenceAdapter(target.url)
    if target.provider == "district" and target.district is not None:
        return DistrictAdapter(target.district)
    raise ConfigError(
        f"{target.provider} has no verified access route or adapter. Use the loopback reference target."
    )
