```
                                                                        
_|                      _|              _|      _|                      
_|    _|_|      _|_|_|        _|_|_|  _|_|_|_|        _|_|_|    _|_|_|  
_|  _|    _|  _|    _|  _|  _|_|        _|      _|  _|        _|    _|  
_|  _|    _|  _|    _|  _|      _|_|    _|      _|  _|        _|    _|  
_|    _|_|      _|_|_|  _|  _|_|_|        _|_|  _|    _|_|_|    _|_|_|  
                    _|                                                  
                _|_|                                                    
```

Overview
- Glue between ingestion (e.g., scraping, sensors) and analytics platforms.
- Filesystem-first: deterministic, human-readable datapaths per entity; database indexes artifacts for fast queries.
- Optional DVC: each datapath can have a `<datapath>.dvc` to offload storage and pull lazily at scale.

Core Concepts
- Entity: defined by `domain`, `entity_type`, `location`, and `name`.
- Location: Pydantic model with ordered `COMPONENTS` to produce stable path segments.
- Datapath: normalized path under `data/` derived from location + entity type + name.
- Registry: created by callers to register/load entity types and to build/parse datapaths.
- Domains/Entity Types: contributed by code that returns `EntityTypeSpec` via `get_entity_specs()` (or via a plugin entry point; see Plugins).

Filesystem Layout
- Example: `data/us_county/states/wa/counties/king/school_boards/seattle_school_boards/`
- Conventions under an entity directory:
  - `raw/` — original files and related download metadata.
  - `processed/` — derived text artifacts and per-file label JSONs: `<basename>.txt.labels.json`.
  - `logs/` — optional logs emitted during scraping/processing.

Data Model
- Entities: `(domain, entity_type, name, location_json)`; unique per tuple.
- RawData: md5 and source/download metadata (url, timestamps, client id/version, filenames).
- ProcessedData: text artifact path, labels JSON (classification), processed timestamp, md5 linkage to RawData.
- RawDataSync and ProcessedDataSync: record external synchronization as `(target, handle)` pairs per Raw/Processed record with `(data_id, target)` uniqueness and `synced_utc` timestamps. Setting a handle for an existing `(data_id, target)` updates it. Examples: target `s3` with handle `s3://bucket/key`, or target `chromadb` with handle `UUID...`.

Plugins & Extensibility
- Add a domain by defining a `Location` model with ordered `COMPONENTS` and returning `EntityTypeSpec` instances:

```python
from pydantic import BaseModel
from logistica.core.types import BaseLocation, EntityTypeSpec

class MyLocation(BaseLocation, BaseModel):
    region: str
    site: str
    COMPONENTS = [("regions", "region"), ("sites", "site")]

def get_entity_specs():
    return [EntityTypeSpec(domain="my_domain", type_name="sensors", location_cls=MyLocation)]
```

- Expose via entry points so installed packages can register types:

```toml
[project.entry-points."logistica.plugins"]
my_domain = "my_package.mydomain"           # module exposing get_entity_specs()
# or
my_domain = "my_package.mydomain:register"  # callable that accepts a registry and calls registry.register(...)
```

CLI
- DB: `uv run logistica db init` | `reset` | `info`
- Plugins: `uv run logistica plugins list-types` (after types are available/installed)
- Sync:
  - Raw: `uv run logistica sync raw get <datapath> <target>` | `set <datapath> <target> <handle>` | `delete <datapath> <target>`
  - Processed: `uv run logistica sync processed get <datapath> <target>` | `set <datapath> <target> <handle>` | `delete <datapath> <target>`

Quick Example
```python
from logistica.core.types import Entity, EntityRegistry
from logistica.domains.us_county.entity_type import USCountyLocation

er = EntityRegistry()
er.ensure_domains_loaded()

e = Entity(
    domain="us_county",
    entity_type="school_boards",
    name="seattle_school_boards",
    location=USCountyLocation(state="WA", county="King"),
)

dp = e.datapath(er)
# data/us_county/states/wa/counties/king/school_boards/seattle_school_boards

e2 = Entity.from_datapath(dp, er)
```

Development
- Setup: `uv sync`
- `uv run logistica db init` to initialize a db 
- Tests: `./run_tests.sh` (unit tests + import-linter).
- Style: Python 3.11, type hints, `pylint`, import-linter contracts, canonical imports via `logistica.*`.
