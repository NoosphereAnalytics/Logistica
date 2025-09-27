import unittest
import typing as t

from logistica.core.types.entity import Entity, EntityTypeSpec, BaseLocation, EntityRegistry
from logistica.domains.us_county.entity_type import USCountyLocation


class TestEntityCore(unittest.TestCase):
    def setUp(self):
        self.registry = EntityRegistry()
        self.registry.ensure_domains_loaded()


    def test_us_county_school_boards_roundtrip(self):
        # Build datapath for default domain us_county
        e = Entity(
            domain="us_county",
            entity_type="school_boards",
            name="seattle_school_boards",
            location=USCountyLocation(state="WA", county="King"),
        )
        dp = e.datapath(self.registry)
        self.assertEqual(
            dp, "data/us_county/states/wa/counties/king/school_boards/seattle_school_boards"
        )

        # Parse back
        e2 = Entity.from_datapath(dp, self.registry)
        self.assertEqual(e2.domain, "us_county")
        self.assertEqual(e2.entity_type, "school_boards")
        self.assertEqual(e2.name, "seattle_school_boards")
        _loc = t.cast(USCountyLocation, e2.location)
        self.assertEqual(_loc.state, "wa")
        self.assertEqual(_loc.county, "king")

    def test_ordering_enforced(self):
        # Wrong order should fail: type before components
        bad = "data/us_county/school_boards/seattle_school_boards/states/wa/counties/king"
        with self.assertRaises(ValueError):
            Entity.from_datapath(bad, self.registry)

    def test_missing_components_or_type(self):
        # Unknown domain has no registered types
        with self.assertRaises(ValueError):
            Entity.from_datapath("data/unknown_domain/x/y/forum/z", self.registry)

    def test_registry_requires_components(self):
        class NoComponentsLocation(BaseLocation):
            # Intentionally omit COMPONENTS
            foo: str  # type: ignore[assignment]

        spec = EntityTypeSpec(
            domain="test_domain", type_name="thing", location_cls=NoComponentsLocation
        )
        with self.assertRaises(ValueError):
            self.registry.register(spec)

    def test_custom_domain_geo_ordering(self):
        # Define a geo domain with explicit ordering
        class USCountyLocation(BaseLocation):
            country: str  # type: ignore[assignment]
            state: str  # type: ignore[assignment]
            county: str  # type: ignore[assignment]

            COMPONENTS = [
                ("countries", "country"),
                ("states", "state"),
                ("counties", "county"),
            ]

        spec = EntityTypeSpec(
            domain="geo",
            type_name="school_boards",
            location_cls=USCountyLocation,
        )
        self.registry.register(spec)

        e = Entity(
            domain="geo",
            entity_type="school_boards",
            name="seattle_school_boards",
            location=USCountyLocation(country="usa", state="wa", county="king"),
        )
        dp = e.datapath(self.registry)
        self.assertEqual(
            dp,
            "data/geo/countries/usa/states/wa/counties/king/school_boards/seattle_school_boards",
        )

        e2 = Entity.from_datapath(dp, self.registry)
        _loc = t.cast(USCountyLocation, e2.location)
        self.assertEqual(_loc.country, "usa")
        self.assertEqual(_loc.state, "wa")
        self.assertEqual(_loc.county, "king")


if __name__ == "__main__":
    unittest.main()
