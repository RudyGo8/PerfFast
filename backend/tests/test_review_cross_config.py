"""P7.6 跨部门互评：管理员配置态读写与默认矩阵。"""

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.review.schema import (
    CrossReviewConfigUpdateSchema,
    CrossReviewDimensionSchema,
    CrossReviewMatrixRowSchema,
)
from app.modules.perf.review.service import CROSS_REVIEW_DIMENSIONS, ReviewService
from app.modules.system.dept.model import DeptModel
from tests.test_review_self_eval_p72 import _seed


@pytest.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session, session.begin():
            yield session
    finally:
        await engine.dispose()


def _admin_auth() -> AuthSchema:
    return AuthSchema(user=CoreUserSchema(id=99, name="管理员"), is_admin=True)


async def _seed_depts(db) -> None:
    await _seed(db)
    db.add_all(
        [
            DeptModel(id=12, name="室外BU", code="D002", status=0),
            DeptModel(id=13, name="研发中心", code="D003", status=0),
        ]
    )
    db.add_all(
        [
            DeptProfileModel(dept_id=12, dept_type="经营体", head_name="室外负责人"),
            DeptProfileModel(dept_id=13, dept_type="非经营体-有战略指标", head_name="研发负责人"),
        ]
    )
    await db.flush()


async def test_cross_config_defaults_and_save(db) -> None:
    await _seed_depts(db)
    service = ReviewService(_admin_auth(), db)

    config = await service.get_cross_review_config()
    assert config.period_code == "TEST-H2"
    assert config.enabled is False
    assert config.peer_weight == 0
    assert config.anonymous is True
    assert config.trim_extremes is True
    assert [dept.name for dept in config.depts] == ["室内BU", "室外BU", "研发中心"]
    assert sum(item.weight for item in config.dimensions) == 100
    assert {row.rater_id for row in config.matrix} == {11, 12, 13}
    for row in config.matrix:
        assert row.rater_id not in row.target_ids
        assert set(row.target_ids).issubset({11, 12, 13})

    dimensions = [
        CrossReviewDimensionSchema(code=item.code, name=item.name, description=item.description, weight=item.weight)
        for item in CROSS_REVIEW_DIMENSIONS
    ]
    saved = await service.save_cross_review_config(
        CrossReviewConfigUpdateSchema(
            period_code="TEST-H2",
            enabled=True,
            peer_weight=10,
            anonymous=False,
            trim_extremes=False,
            dimensions=dimensions,
            matrix=[
                CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12, 13]),
                CrossReviewMatrixRowSchema(rater_id=12, target_ids=[11]),
                CrossReviewMatrixRowSchema(rater_id=13, target_ids=[]),
            ],
        )
    )
    assert saved.enabled is True
    assert saved.peer_weight == 10
    assert saved.anonymous is False
    assert saved.trim_extremes is False
    assert saved.matrix[0].target_ids == [12, 13]

    reloaded = await ReviewService(_admin_auth(), db).get_cross_review_config("TEST-H2")
    assert reloaded.enabled is True
    assert reloaded.peer_weight == 10
    assert reloaded.matrix[1].target_ids == [11]


async def test_presentation_import_accepts_csv(db) -> None:
    await _seed_depts(db)
    service = ReviewService(_admin_auth(), db)
    contents = (
        "述职人,部门,签约组织,目标达成分,目标达成分(去极值),组织与团队建设分,"
        "组织与团队建设分(去极值),AI建设分,AI建设分(去极值),备注\n"
        "室内负责人,室内BU,室内BU,90,91,80,81,70,71,CSV 导入\n"
    ).encode()
    result = await service.import_presentation_scores(contents, period_code="TEST-H2")
    assert result.created == 1
    assert result.updated == 0
    assert not result.skipped


async def test_cross_config_requires_admin_and_valid_weights(db) -> None:
    await _seed_depts(db)
    with pytest.raises(CustomException):
        await ReviewService(AuthSchema(user=CoreUserSchema(id=1, name="运营")), db).get_cross_review_config()

    service = ReviewService(_admin_auth(), db)
    with pytest.raises(CustomException):
        await service.save_cross_review_config(
            CrossReviewConfigUpdateSchema(
                period_code="TEST-H2",
                enabled=True,
                peer_weight=10,
                dimensions=[CrossReviewDimensionSchema(code="x", name="x", weight=90)],
                matrix=[],
            )
        )
    with pytest.raises(CustomException):
        await service.save_cross_review_config(
            CrossReviewConfigUpdateSchema(
                period_code="TEST-H2",
                enabled=True,
                peer_weight=0,
                dimensions=[
                    CrossReviewDimensionSchema(code=item.code, name=item.name, description=item.description, weight=item.weight)
                    for item in CROSS_REVIEW_DIMENSIONS
                ],
                matrix=[],
            )
        )
