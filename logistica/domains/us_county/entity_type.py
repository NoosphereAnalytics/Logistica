"""
A domain for entities tracked on a per county basis, within the United States.

Datapath example:
    data/us_county/states/wa/counties/king/school_boards/seattle_school_boards
"""

from pydantic import BaseModel

import typing as t

from logistica.core.types.entity import BaseLocation, EntityTypeSpec, EntityRegistry 


class USCountyLocation(BaseLocation, BaseModel):
    state: str
    county: str

    # datapath will be: <data>/<domain>/states/<state>/counties/<county>/<entity_type>/<entity_name>
    COMPONENTS = [("states", "state"), ("counties", "county")]


def get_entity_specs() -> t.List[EntityTypeSpec]:
    """Return a list of entity specs to register at startup.
    """
    return [
        EntityTypeSpec(domain="us_county", type_name="school_boards", location_cls=USCountyLocation),
        EntityTypeSpec(domain="us_county", type_name="councils", location_cls=USCountyLocation)
    ]
