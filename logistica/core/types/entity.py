"""Domain-agnostic Entity, Location, and registry for datapath construction/parsing.

An Entity is identified by a domain, an entity_type (unique within its domain), a
Location (ordered key/value pairs), and a name. Entities can be converted to/from
filesystem datapaths under the `data/` directory and synced to the SQL DB.
"""

from __future__ import annotations

import json
import os
import pkgutil
import typing as t
from dataclasses import dataclass
from importlib import metadata as importlib_metadata

from pydantic import BaseModel, Field 

from .annotations import snake_case_and_lower
from logistica.infrastructure.logging.universal_logger import setup_logger


log = setup_logger()


def _slugify_value(value: str) -> str:
    """Simple path-safe slugification for values: lowercase, spaces->_, strip invalids."""
    v = value.strip().lower().replace(" ", "_")
    # allow a-z, 0-9, underscore, dash, and dot in hostnames/ids
    return "".join(ch for ch in v if ("a" <= ch <= "z") or ("0" <= ch <= "9") or ch in "._-")


class BaseLocation(BaseModel):
    """Base interface for Locations. Must emit ordered key/value components.

    Recommended: define a class attribute `COMPONENTS` as a list of
    (path_key, field_name) tuples to enforce consistent ordering.
    """

    COMPONENTS: t.ClassVar[t.Optional[list[tuple[str, str]]]] = None

    def to_components(self) -> list[tuple[str, str]]:
        if self.COMPONENTS is None:
            raise NotImplementedError(
                "Location classes must define COMPONENTS or override to_components()"
            )
        return [(key, getattr(self, field)) for key, field in self.COMPONENTS]

    @classmethod
    def from_components(cls, components: list[tuple[str, str]]) -> "BaseLocation":
        if cls.COMPONENTS is None:
            # Fallback: try best-effort mapping by singularizing keys
            kwargs: dict[str, str] = {}
            for k, v in components:
                singular = k[:-1] if k.endswith("s") else k
                kwargs[singular if singular in cls.model_fields else k] = v  # type: ignore[attr-defined]
            return cls(**kwargs)

        expected_keys = [k for k, _ in cls.COMPONENTS]
        actual_keys = [k for k, _ in components]
        if actual_keys != expected_keys:
            raise ValueError(
                f"Component keys out of order. Expected {expected_keys}, got {actual_keys}"
            )
        kwargs = {field: value for (key, field), (_, value) in zip(cls.COMPONENTS, components)}
        return cls(**kwargs)

    def to_ordered_json(self) -> str:
        # Ensure stable ordering for JSON persistence
        comps = [(k, _slugify_value(v)) for k, v in self.to_components()]
        return json.dumps(comps, separators=(",", ":"))


@dataclass(frozen=True)
class EntityTypeSpec:
    domain: str
    type_name: str
    location_cls: type[BaseLocation]

    def build_datapath(self, location: BaseLocation, entity_name: str) -> str:
        parts = ["data", self.domain]
        for k, v in location.to_components():
            parts.extend([k, _slugify_value(v)])
        parts.extend([self.type_name, entity_name])
        return os.path.sep.join(parts)


class EntityRegistry:
    def __init__(self) -> None:
        self._by_domain: dict[str, dict[str, EntityTypeSpec]] = {}
        self._domains_loaded = False

    def register(self, spec: EntityTypeSpec) -> None:
        d = self._by_domain.setdefault(spec.domain, {})
        if spec.type_name in d:
            raise ValueError(f"Duplicate entity type '{spec.type_name}' in domain '{spec.domain}'")
        # Enforce that Location declares explicit ordering via COMPONENTS
        if getattr(spec.location_cls, "COMPONENTS", None) is None:
            raise ValueError(
                f"Location class for {spec.domain}:{spec.type_name} must define COMPONENTS ordering"
            )
        d[spec.type_name] = spec

    def get(self, domain: str, type_name: str) -> EntityTypeSpec:
        try:
            return self._by_domain[domain][type_name]
        except KeyError:
            raise KeyError(f"Unknown entity type '{type_name}' for domain '{domain}'")

    def list_types(self, domain: str) -> set[str]:
        return set(self._by_domain.get(domain, {}).keys())

    def list_domains(self) -> set[str]:
        return set(self._by_domain.keys())

    def list_all(self) -> dict[str, set[str]]:
        return {d: set(types.keys()) for d, types in self._by_domain.items()}

    def ensure_domains_loaded(self, reload=False) -> None:
        if self._domains_loaded and not reload:
            return
        # Primary path: load installed plugins via entry points.
        loaded_any = False
        try:
            eps = importlib_metadata.entry_points()
            for ep in eps.select(group="logistica.plugins"):
                try:
                    obj = ep.load()
                except Exception:
                    continue
                try:
                    #  - module/object with .get_entity_specs() -> Iterable[EntityTypeSpec]
                    if callable(obj):
                        obj(self)  # type: ignore[misc]
                        loaded_any = True
                    elif hasattr(obj, "get_entity_specs"):
                        for spec in obj.get_entity_specs():  # type: ignore[attr-defined]
                            self.register(spec)
                        loaded_any = True
                except Exception as e:
                    log.warning(f"failed to load third party entity spec: {e}")
                    # Best-effort: ignore third-party failures
                    continue
        except Exception:
            # If entry point loading fails for any reason, we'll try a dev fallback below.
            pass

        # Dev fallback: discover in-repo domains when running from source without install.
        if not loaded_any:
            try:
                import logistica.domains as domains_pkg  # type: ignore

                pkg_path = domains_pkg.__path__  # type: ignore[attr-defined]
                for _, name, _ in pkgutil.iter_modules(pkg_path):
                    mod_name = f"logistica.domains.{name}.entity_type"
                    try:
                        mod = __import__(mod_name, fromlist=["register"])  # type: ignore
                        if hasattr(mod, "get_entity_specs"):
                            for spec in mod.get_entity_specs():  # type: ignore[attr-defined]
                                self.register(spec)
                    except ModuleNotFoundError:
                        continue
                    except Exception:
                        continue
            except Exception:
                # domains package not present; ignore
                pass

        self._domains_loaded = True


class Entity(BaseModel):
    """Domain-agnostic entity container."""

    domain: snake_case_and_lower
    entity_type: snake_case_and_lower
    name: snake_case_and_lower
    location: BaseLocation = Field()
    url: t.Optional[str] = Field(
        default=None,
        description="Optional canonical URL associated with the entity.",
    )

    def datapath(self, registry: EntityRegistry) -> str:
        """Construct a well-formed datapath into the data store."""
        spec = registry.get(self.domain, self.entity_type)
        return spec.build_datapath(self.location, self.name)

    @classmethod
    def from_datapath(cls, filepath: str, registry: EntityRegistry) -> "Entity":
        """Parse an entity from a path into the data store.

        Expected pattern: data/<domain>/<k1>/<v1>/.../<kN>/<vN>/<entity_type>/<entity_name>
        """
        registry.ensure_domains_loaded()
        parts = filepath.split(os.path.sep)
        try:
            i = parts.index("data")
        except ValueError:
            raise ValueError(
                f"Could not parse {filepath}, a well formed datapath should start with 'data/'"
            )

        if len(parts) < i + 3:
            raise ValueError(f"Could not parse domain and entity info from {filepath}")

        domain = parts[i + 1]
        known_types = registry.list_types(domain)
        if not known_types:
            raise ValueError(f"No registered entity types for domain '{domain}'")

        # Collect key/value pairs until we hit a segment matching a known type in this domain
        j = i + 2
        components: list[tuple[str, str]] = []
        entity_type = None
        while j < len(parts):
            segment = parts[j]
            if segment in known_types:
                entity_type = segment
                j += 1
                break
            if j + 1 >= len(parts):
                raise ValueError(f"Malformed datapath, key without value near '{segment}' in {filepath}")
            key, value = parts[j], parts[j + 1]
            components.append((key, value))
            j += 2

        if entity_type is None:
            raise ValueError(f"No entity type segment found for domain '{domain}' in {filepath}")
        if j >= len(parts):
            raise ValueError(f"Missing entity name for {filepath}")

        entity_name = parts[j]
        spec = registry.get(domain, entity_type)

        # Instantiate the location model using declared ordering
        try:
            location = spec.location_cls.from_components(components)
        except Exception as e:
            raise ValueError(f"Failed to construct location for {filepath}: {e}")

        return Entity(domain=domain, entity_type=entity_type, name=entity_name, location=location)

    # --- DB helpers -------------------------------------------------------
    def to_location_json(self) -> str:
        return self.location.to_ordered_json()
