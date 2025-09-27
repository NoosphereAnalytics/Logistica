"""Helpers to sync Entities to the SQL database."""

import json
from sqlalchemy.orm import Session

from logistica.core.types.entity import Entity
from .models import SQAEntity


def upsert_entity(session: Session, entity: Entity) -> SQAEntity:
    """Insert or update an Entity row based on the unique constraint.

    Uniqueness: (domain, entity_type, name, location_json)
    """
    loc_json = entity.to_location_json()
    found = (
        session.query(SQAEntity)
        .filter(
            SQAEntity.domain == entity.domain,
            SQAEntity.entity_type == entity.entity_type,
            SQAEntity.name == entity.name,
            SQAEntity.location_json == loc_json,
        )
        .one_or_none()
    )
    if found is None:
        found = SQAEntity(
            domain=entity.domain,
            entity_type=entity.entity_type,
            name=entity.name,
            location_json=loc_json,
            # Optional metadata (may not exist on all Entity variants)
            url=getattr(entity, "url", None),
        )
        session.add(found)
    else:
        # Update mutable metadata
        found.url = getattr(entity, "url", None)
    return found
