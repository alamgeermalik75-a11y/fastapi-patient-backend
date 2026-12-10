"""Profile form rules on the server: same as the app's lib/core/validators.dart."""

import pytest
from pydantic import ValidationError

from app.schemas.profile import ProfileCreateOrUpdate


def make(**kw):
    data = dict(parent_name="Ahmad Ali", child_name="Zayd", phone="03001234567")
    data.update(kw)
    return ProfileCreateOrUpdate(**data)


def test_values_are_cleaned():
    p = make(parent_name="  Sana   Ahmed ", child_name="احمد", phone="+92 300 1234567", age="6")
    assert p.parent_name == "Sana Ahmed"
    assert p.child_name == "احمد"
    assert p.phone == "03001234567"
    assert p.age == 6


@pytest.mark.parametrize("field", ["parent_name", "child_name"])
@pytest.mark.parametrize("name", ["Ali.", "Ali2", "A", "Ali@Khan", "  ", "a" * 62])
def test_bad_names_rejected(field, name):
    with pytest.raises(ValidationError):
        make(**{field: name})


@pytest.mark.parametrize("phone", ["", "0300123456", "030012345678", "0421234567", "0300abc4567"])
def test_bad_phones_rejected(phone):
    with pytest.raises(ValidationError):
        make(phone=phone)


@pytest.mark.parametrize("age", [0, 18, 100])
def test_child_age_out_of_range(age):
    with pytest.raises(ValidationError):
        make(age=age)
