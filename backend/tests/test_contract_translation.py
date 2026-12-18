import asyncio
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.core.exceptions import CustomException
from app.modules.ai.harness import translation
from app.modules.perf.contract_ai import service
from app.modules.perf.contract_ai.schema import ContractTranslationRequest


@pytest.fixture
def fixture(monkeypatch):
    translation._CACHE.clear()
    auth = Obj(user=Obj(id=5), identity={"role_code": "finance"}, permissions=["module_perf:contract:query"])
    ai = service.ContractAiService(auth, None)
    sheet = Obj(
        contract=Obj(
            approval_status="rejected",
            reject_reason=None,
            approval_records=[
                Obj(action="reject", comment="旧意见"),
                Obj(action="reject", comment="权重 5%"),
            ],
        ),
        targets=[Obj(uuid="row1", measure_dimension="销售额 ≥ 10 万元")],
        field_permissions={"measureDim": "read"},
    )
    ai.contracts.target_sheet = AsyncMock(return_value=sheet)
    model = AsyncMock(return_value=translation.Translation(text="Weight 5%"))
    monkeypatch.setattr(translation, "budgeted_call", model)
    monkeypatch.setattr(service, "load_chat_model", AsyncMock(return_value=(object(), "test")))
    monkeypatch.setattr(service, "release_db_session", AsyncMock())
    yield ai, sheet, model
    translation._CACHE.clear()


def test_rejection_cache_scope_and_current_source(fixture):
    ai, sheet, model = fixture
    request = ContractTranslationRequest(contract_id=5, field="rejection")
    result = asyncio.run(ai.translate(request))
    assert result.source == "权重 5%" and result.translation == "Weight 5%"
    assert asyncio.run(ai.translate(request)) == result
    assert ai.contracts.target_sheet.await_count == 2 and model.await_count == 1
    ai.auth.identity["role_code"] = "hr"
    asyncio.run(ai.translate(request))
    sheet.contract.reject_reason = "调整到 5%"
    asyncio.run(ai.translate(request))
    assert model.await_count == 3
    sheet.contract.approval_status = "draft"
    with pytest.raises(CustomException):
        asyncio.run(ai.translate(request))
    assert model.await_count == 3


def test_filtered_or_hidden_row_cannot_reuse_translation(fixture):
    ai, sheet, model = fixture
    request = ContractTranslationRequest(contract_id=1, field="measure_dimension", target_uuid="row1")
    model.return_value = translation.Translation(text="Sales ≥ 10 ten thousand yuan")
    assert asyncio.run(ai.translate(request)).source == "销售额 ≥ 10 万元"
    sheet.field_permissions.clear()
    with pytest.raises(CustomException):
        asyncio.run(ai.translate(request))
    sheet.field_permissions["measureDim"] = "edit"
    sheet.targets.clear()
    with pytest.raises(CustomException):
        asyncio.run(ai.translate(request))
    assert model.await_count == 1


@pytest.mark.parametrize("output", ["Weight 50%", "Weight 5", "Weight 5% or 5%", "权重 5%"])
def test_unsafe_translation_is_not_cached(fixture, output):
    ai, _, model = fixture
    model.return_value = translation.Translation(text=output)
    with pytest.raises(CustomException):
        asyncio.run(ai.translate(ContractTranslationRequest(contract_id=5, field="rejection")))
    assert not translation._CACHE


def test_no_arbitrary_model_input():
    with pytest.raises(ValidationError):
        ContractTranslationRequest(contract_id=5, field="rejection", source="arbitrary")
