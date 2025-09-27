import re

from pydantic.functional_validators import AfterValidator
from typing_extensions import Annotated


def value_is_snake_case_and_lower(v):
    """Ensures a value is in snake case."""
    assert bool(re.match(r"^[_a-z]+$", v)) == True
    return v


def value_is_yyyy_mm_dd(v):
    assert bool(re.match(r"^\d{4}-\d{2}-\d{2}$", v)) == True
    return v


# Naming conventions throughout the codebase rely on lowercase snake case values to be consistent. e.g. counties
snake_case_and_lower = Annotated[str, AfterValidator(value_is_snake_case_and_lower)]
yyyy_mm_dd = Annotated[str, AfterValidator(value_is_yyyy_mm_dd)]
