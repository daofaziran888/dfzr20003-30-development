"""经费分项对账示例数据：评估周期、费用票据和已封存的评审对账批次。

金额单位统一为元。一季度的批次已按 2026-03-31 上午的票据集合封存：
两笔实付合计 20000 元、一笔未付款承诺 10000 元；结账日傍晚才补录的
3000 元补充支付回执不在快照内，留给后续补审。
"""
from __future__ import annotations

from typing import Any

CYCLE_SEED: list[dict[str, Any]] = [
    {
        "id": 1,
        "acceptance_no": "SL-2026-0001",
        "quarter": "2026Q1",
        "expense_quarter": "2026Q1",
        "subject": "2026年一季度传承资助执行评估",
        "evaluation_id": 1,
        "status": "待签认",
        "source_quarter": None,
        "note": "一季度评估已有受理号，等待用评审对账批次签认经费执行结果。",
    },
    {
        "id": 2,
        "acceptance_no": "SL-2026-0002",
        "quarter": "2026Q2",
        "expense_quarter": "2026Q1",
        "subject": "2026年二季度补充评估",
        "evaluation_id": 2,
        "status": "筹备中",
        "source_quarter": "2026Q1",
        "source_cycle_id": 1,
        "note": "承接一季度结账日迟到票据的补审，费用仍归原季 2026Q1，保留补票位置。",
    },
]

RECEIPT_SEED: list[dict[str, Any]] = [
    {
        "id": 1,
        "receipt_no": "RCP-2026Q1-001",
        "quarter": "2026Q1",
        "item": "材料采购",
        "nature": "实付",
        "amount": 12000,
        "payment_confirmed": True,
        "receipt_status": "已确认",
        "payment_date": "2026-02-18",
        "registered_at": "2026-02-20T10:00:00",
        "note": "银行回单，盖章齐全",
        "batch_no": "DZ-2026Q1-001",
    },
    {
        "id": 2,
        "receipt_no": "RCP-2026Q1-002",
        "quarter": "2026Q1",
        "item": "师徒授课劳务",
        "nature": "实付",
        "amount": 8000,
        "payment_confirmed": True,
        "receipt_status": "已确认",
        "payment_date": "2026-03-12",
        "registered_at": "2026-03-14T15:30:00",
        "note": "劳务签收单与银行回单",
        "batch_no": None,
    },
    {
        "id": 3,
        "receipt_no": "RCP-2026Q1-003",
        "quarter": "2026Q1",
        "item": "展陈布展尾款",
        "nature": "承诺",
        "amount": 10000,
        "payment_confirmed": False,
        "receipt_status": "已确认",
        "payment_date": "",
        "registered_at": "2026-03-20T09:10:00",
        "note": "已签承诺书，尚未取得支付确认，不得计入实付",
        "batch_no": None,
    },
    {
        "id": 4,
        "receipt_no": "RCP-2026Q1-004",
        "quarter": "2026Q1",
        "item": "补充材料采购",
        "nature": "实付",
        "amount": 3000,
        "payment_confirmed": True,
        "receipt_status": "已确认",
        "payment_date": "2026-03-30",
        "registered_at": "2026-03-31T17:20:00",
        "note": "结账日傍晚迟到的盖章补充支付回执，明确归属原季",
        "batch_no": None,
    },
]

BATCH_SEED: list[dict[str, Any]] = [
    {
        "batch_no": "DZ-2026Q1-001",
        "quarter": "2026Q1",
        "acceptance_no": "SL-2026-0001",
        "evaluation_id": 1,
        "cycle_id": 1,
        "kind": "首次对账",
        "status": "待签认",
        "created_at": "2026-03-31T09:00:00",
        "created_by": "资助经费专员",
        "parent_batch_no": None,
        "actual_total": 20000,
        "commitment_total": 10000,
        "pending_total": 0,
        "lines": [
            {
                "receipt_no": "RCP-2026Q1-001",
                "item": "材料采购",
                "nature": "实付",
                "counts_as_actual": True,
                "amount": 12000,
                "payment_confirmed": True,
                "payment_date": "2026-02-18",
                "receipt_status": "已确认",
                "note": "银行回单，盖章齐全",
            },
            {
                "receipt_no": "RCP-2026Q1-002",
                "item": "师徒授课劳务",
                "nature": "实付",
                "counts_as_actual": True,
                "amount": 8000,
                "payment_confirmed": True,
                "payment_date": "2026-03-12",
                "receipt_status": "已确认",
                "note": "劳务签收单与银行回单",
            },
            {
                "receipt_no": "RCP-2026Q1-003",
                "item": "展陈布展尾款",
                "nature": "承诺",
                "counts_as_actual": False,
                "amount": 10000,
                "payment_confirmed": False,
                "payment_date": "",
                "receipt_status": "已确认",
                "note": "已签承诺书，尚未取得支付确认，不得计入实付",
            },
        ],
        "supplement_request_ids": [],
        "signed_at": None,
        "signed_by": None,
    },
]

SUPPLEMENT_REQUEST_SEED: list[dict[str, Any]] = []
