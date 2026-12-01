from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from marshmallow import ValidationError

from app.schemas import (
    CategoryInSchema,
    LoginSchema,
    RecordInSchema,
    RecordOutSchema,
    RegisterSchema,
    RoleUpdateSchema,
    UserOutSchema,
)


def test_register_schema_trims_name():
    data = RegisterSchema().load({"name": "  ivan  ", "password": "StrongPass123"})
    assert data["name"] == "ivan"


def test_register_schema_rejects_unknown_role_field():
    with pytest.raises(ValidationError) as error:
        RegisterSchema().load(
            {"name": "ivan", "password": "StrongPass123", "role": "admin"}
        )
    assert "role" in error.value.messages


def test_register_schema_rejects_short_password():
    with pytest.raises(ValidationError) as error:
        RegisterSchema().load({"name": "ivan", "password": "short"})
    assert "password" in error.value.messages


def test_login_schema_requires_both_fields():
    with pytest.raises(ValidationError) as error:
        LoginSchema().load({})
    assert set(error.value.messages) == {"name", "password"}


def test_category_schema_rejects_null_owner():
    with pytest.raises(ValidationError) as error:
        CategoryInSchema().load({"name": "Hobby", "user_id": None})
    assert "user_id" in error.value.messages


def test_record_schema_converts_amount_to_decimal():
    data = RecordInSchema().load({"category_id": 1, "amount": 150.5})
    assert data["amount"] == Decimal("150.5")
    assert isinstance(data["amount"], Decimal)


@pytest.mark.parametrize(
    "payload, field",
    [
        ({"amount": 10}, "category_id"),
        ({"category_id": 1}, "amount"),
        ({"category_id": 1, "amount": 0}, "amount"),
        ({"category_id": 1, "amount": "many"}, "amount"),
        ({"category_id": 1, "amount": 10000000000}, "amount"),
        ({"category_id": "1", "amount": 10}, "category_id"),
        ({"category_id": 0, "amount": 10}, "category_id"),
    ],
)
def test_record_schema_rejects_invalid_payloads(payload, field):
    with pytest.raises(ValidationError) as error:
        RecordInSchema().load(payload)
    assert field in error.value.messages


def test_role_schema_accepts_only_known_roles():
    assert RoleUpdateSchema().load({"role": "auditor"}) == {"role": "auditor"}
    with pytest.raises(ValidationError):
        RoleUpdateSchema().load({"role": "superuser"})


def test_user_output_schema_hides_password_hash():
    user = SimpleNamespace(id=1, name="ivan", role="user", password_hash="secret")
    assert UserOutSchema().dump(user) == {"id": 1, "name": "ivan", "role": "user"}


def test_record_output_schema_serializes_amount_and_time():
    record = SimpleNamespace(
        id=1,
        user_id=1,
        category_id=2,
        created_at=datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc),
        amount=Decimal("150.50"),
    )
    data = RecordOutSchema().dump(record)
    assert data["amount"] == 150.5
    assert data["created_at"].startswith("2026-10-05T12:00:00")
