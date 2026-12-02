"""只读数据质量巡检：发现演示/测试数据与无评价依据的「假校准」汇总。

从 backend 运行 `python -m scripts.audit_data_quality`。全程只读（仅 SELECT），
不修改任何数据；发现问题时以非零码退出，便于接入 CI 或定期巡检。

巡检项：
1. 演示常量汇总：biz_perf_summary 仍生效且输入分恒为 85/80/82/78、综合 83（旧系统硬编码产物）。
2. 迁移演示合约：biz_contract 仍生效但无创建人（created_id 为空，ETL 导入的演示草稿）。
3. 测试部门泄漏：仍生效的合约/自评/评审归属于名称含「测试」的部门。
4. 假校准汇总：biz_perf_summary 状态为 calibrated，但同周期同部门没有已完成（finalized）评审。
"""

import asyncio

from sqlalchemy import text

from app.core.database import async_db_session

CHECKS: tuple[tuple[str, str], ...] = (
    (
        "演示常量汇总(85/80/82/78→83)",
        """
        SELECT count(*) FROM biz_perf_summary
        WHERE is_deleted = false
          AND contract_final_score = 85 AND goal_score = 80
          AND team_score = 82 AND ai_score = 78 AND comprehensive_score = 83
        """,
    ),
    (
        "迁移演示合约(无创建人)",
        "SELECT count(*) FROM biz_contract WHERE is_deleted = false AND created_id IS NULL",
    ),
    (
        "测试部门泄漏(合约/自评/评审)",
        """
        SELECT
          (SELECT count(*) FROM biz_contract c JOIN sys_dept d ON d.id = c.dept_id
            WHERE c.is_deleted = false AND d.name LIKE '%测试%')
        + (SELECT count(*) FROM biz_self_eval s JOIN sys_dept d ON d.id = s.dept_id
            WHERE s.is_deleted = false AND d.name LIKE '%测试%')
        + (SELECT count(*) FROM biz_score_review r JOIN sys_dept d ON d.id = r.dept_id
            WHERE r.is_deleted = false AND d.name LIKE '%测试%')
        """,
    ),
    (
        "假校准汇总(calibrated 但无已完成评审)",
        """
        SELECT count(*) FROM biz_perf_summary p
        WHERE p.is_deleted = false AND p.status = 'calibrated'
          AND NOT EXISTS (
            SELECT 1 FROM biz_score_review r
            WHERE r.is_deleted = false AND r.status = 'finalized'
              AND r.period_id = p.period_id AND r.dept_id = p.dept_id
          )
        """,
    ),
)


async def run() -> int:
    issues = 0
    async with async_db_session() as db:
        for label, sql in CHECKS:
            count = int((await db.execute(text(sql))).scalar() or 0)
            flag = "FAIL" if count else "ok"
            print(f"[{flag}] {label}: {count}")
            issues += count
    print(f"\n合计问题行：{issues}")
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
