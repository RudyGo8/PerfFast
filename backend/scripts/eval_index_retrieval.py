"""指标检索质量评估与相似度阈值校准（离线、可重复执行）。

用法：

```bash
# 1) 检索评估：默认读开发库全部启用指标；也可用 --rows 读导出的 JSON 快照
uv run python scripts/eval_index_retrieval.py --dataset tests/fixtures/index_retrieval_eval.json

# 2) 阈值校准：需要人工标注的相似度样本（label = duplicate / related / unrelated）
uv run python scripts/eval_index_retrieval.py --calibrate tests/fixtures/index_similarity_labels.json
```

口径与限制：

- 检索评估只复算**关键词召回**（与线上 ``perf_metric_search`` 同一套 ``terms/overlap``），
  不调用 Embedding，因此衡量的是「向量关闭/降级」路径，不代表完整语义检索质量；
- 数据集里的人工标注只覆盖给定查询，未覆盖的指标按不相关处理；
- 没有人工标注样本时不得声称阈值已校准：默认阈值仍为暂定参数。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.modules.perf.index_ai.terms import expand, overlap  # noqa: E402


def _row_text(row: dict) -> str:
    return " ".join(
        str(row.get(key) or "") for key in ("name", "definition", "category", "index_type")
    )


def _rank(query: str, rows: list[dict]) -> list[dict]:
    """与工具同一打分口径：名称完全一致优先，其次关键词覆盖度。"""
    scored = []
    for row in rows:
        exact = 1.0 if str(row.get("name") or "").strip() == query.strip() else 0.0
        keyword = overlap(expand(query), _row_text(row))
        score = exact * 100 + keyword * 60
        if score > 0:
            scored.append({**row, "score": score})
    scored.sort(key=lambda item: (-item["score"], str(item.get("name"))))
    return scored


def evaluate(dataset: dict, rows: list[dict], k_values: tuple[int, ...] = (1, 3, 5, 10)) -> dict:
    queries = dataset.get("queries") or []
    by_name = {str(row.get("name") or ""): row for row in rows}
    result: dict = {"queries": len(queries), "metrics": {}, "misses": []}
    ranks: dict[int, list[float]] = {k: [] for k in k_values}
    precision: dict[int, list[float]] = {k: [] for k in k_values}
    recall: dict[int, list[float]] = {k: [] for k in k_values}
    for item in queries:
        query = str(item.get("query") or "")
        relevant = [name for name in item.get("relevant") or [] if name in by_name]
        ranked = _rank(query, rows)
        position = next(
            (index + 1 for index, row in enumerate(ranked) if row.get("name") in relevant), None
        )
        if not relevant:
            result["misses"].append({"query": query, "reason": "标注指标不在当前指标集（已跳过）"})
            continue
        if position is None:
            result["misses"].append({"query": query, "reason": "没有任何召回"})
        for k in k_values:
            hits = [row for row in ranked[:k] if row.get("name") in relevant]
            ranks[k].append(1.0 / position if position and position <= k else 0.0)
            precision[k].append(len(hits) / k)
            recall[k].append(len(hits) / len(relevant))
    for k in k_values:
        result["metrics"][f"@{k}"] = {
            "precision": round(sum(precision[k]) / len(precision[k]), 4) if precision[k] else None,
            "recall": round(sum(recall[k]) / len(recall[k]), 4) if recall[k] else None,
            "mrr": round(sum(ranks[k]) / len(ranks[k]), 4) if ranks[k] else None,
        }
    return result


def calibrate(pairs: list[dict], thresholds: list[float]) -> dict:
    """在人工标注样本上扫阈值：duplicate 为正例，related 记半分，unrelated 为负例。"""
    rows = []
    for threshold in thresholds:
        tp = fp = fn = 0.0
        for pair in pairs:
            predicted = float(pair.get("similarity") or 0) >= threshold
            label = pair.get("label")
            positive = label == "duplicate"
            related = label == "related"
            if predicted and positive:
                tp += 1
            elif predicted and related:
                tp += 0.5
                fp += 0.5
            elif predicted:
                fp += 1
            elif positive:
                fn += 1
            elif related:
                fn += 0.5
        precision = tp / (tp + fp) if tp + fp else None
        recall = tp / (tp + fn) if tp + fn else None
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision and recall
            else None
        )
        rows.append(
            {
                "threshold": threshold,
                "precision": round(precision, 4) if precision is not None else None,
                "recall": round(recall, 4) if recall is not None else None,
                "f1": round(f1, 4) if f1 is not None else None,
            }
        )
    best = max(
        (row for row in rows if row["f1"] is not None), key=lambda row: row["f1"], default=None
    )
    return {"samples": len(pairs), "rows": rows, "best": best}


async def _load_rows_from_db() -> list[dict]:
    from sqlalchemy import select

    import app.api.v1.routers  # noqa: F401  初始化 ORM mapper
    from app.core.database import async_db_session
    from app.modules.perf.index.model import IndexLibraryModel

    async with async_db_session() as db:
        rows = (
            await db.execute(
                select(
                    IndexLibraryModel.id,
                    IndexLibraryModel.name,
                    IndexLibraryModel.definition,
                    IndexLibraryModel.category,
                    IndexLibraryModel.index_type,
                    IndexLibraryModel.status,
                ).where(
                    IndexLibraryModel.is_deleted.is_(False),
                    IndexLibraryModel.status == 0,
                )
            )
        ).all()
    return [
        {
            "id": row.id,
            "name": row.name,
            "definition": row.definition or "",
            "category": row.category,
            "index_type": row.index_type,
            "status": row.status,
        }
        for row in rows
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="指标检索评估与阈值校准")
    parser.add_argument("--dataset", default="tests/fixtures/index_retrieval_eval.json")
    parser.add_argument("--rows", help="指标快照 JSON；缺省读开发库")
    parser.add_argument("--calibrate", help="相似度标注样本 JSON")
    parser.add_argument("--thresholds", default="0.5,0.55,0.6,0.65,0.7,0.72,0.75,0.8,0.85")
    args = parser.parse_args()

    if args.calibrate:
        pairs = json.loads(Path(args.calibrate).read_text(encoding="utf-8"))
        thresholds = [float(value) for value in args.thresholds.split(",")]
        print(json.dumps(calibrate(pairs, thresholds), ensure_ascii=False, indent=2))
        return 0

    dataset_path = Path(args.dataset)
    if not dataset_path.exists():
        print(f"数据集不存在：{dataset_path}", file=sys.stderr)
        return 2
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    rows = json.loads(Path(args.rows).read_text(encoding="utf-8")) if args.rows else asyncio.run(_load_rows_from_db())
    result = evaluate(dataset, rows)
    result["scope"] = {
        "rows": len(rows),
        "semantic": False,
        "note": "仅关键词召回路径；未调用 Embedding，不代表完整语义检索质量",
        "dataset": str(dataset_path),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
