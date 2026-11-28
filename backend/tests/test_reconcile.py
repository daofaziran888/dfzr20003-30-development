"""经费分项对账测试：票据合并、实付/承诺分栏、签认补票与旧批次复算。"""
from __future__ import annotations

import csv
import io

import pytest

from app.services.reconcile import reconcile
from app.store import store

EVALUATION_SYNC_FIELDS = [
    "对账批次编号", "实付合计", "承诺金额", "待补事项",
    "签认状态", "签认人", "签认时间", "补审状态",
]


@pytest.fixture(autouse=True)
def reset_reconcile() -> None:
    """每个用例都从结账当日 09:00 的快照重新开始。"""
    reconcile.reset()
    for entry in store.rows("evaluation"):
        for field in EVALUATION_SYNC_FIELDS:
            entry.pop(field, None)


def test_first_quarter_has_frozen_batch_with_split_totals():
    batches = reconcile.batches(quarter="2026Q1")
    assert len(batches) == 1
    batch = batches[0]
    assert batch["batch_no"] == "DZ-2026Q1-001"
    assert batch["acceptance_no"] == "SL-2026-0001"
    assert batch["actual_total"] == 20_000
    assert batch["commitment_total"] == 10_000
    assert batch["receipt_nos"] == [
        "RCP-2026Q1-001", "RCP-2026Q1-002", "RCP-2026Q1-003",
    ]


def test_commitment_is_not_counted_as_actual_payment():
    batch = reconcile.get_batch("DZ-2026Q1-001")
    commitment = next(
        line for line in batch["lines"] if line["receipt_no"] == "RCP-2026Q1-003"
    )
    assert commitment["nature"] == "承诺"
    assert commitment["payment_confirmed"] is False
    assert commitment["counts_as_actual"] is False
    assert batch["actual_total"] == sum(
        line["amount"] for line in batch["lines"] if line["counts_as_actual"]
    )


def test_late_receipt_stays_out_of_frozen_batch():
    detail = reconcile.cycle_receipts(1)
    late = next(
        row for row in detail["receipts"] if row["receipt_no"] == "RCP-2026Q1-004"
    )
    assert late["batch_no"] is None
    assert late["quarter"] == "2026Q1"
    assert late["可入账"] is True
    assert detail["summary"]["actual_total"] == 23_000
    assert detail["summary"]["unbatched_receipt_nos"] == ["RCP-2026Q1-004"]


def test_building_supplement_batch_rejects_double_counting():
    result = reconcile.build_batch(cycle_id=2)
    assert result["ok"] is True
    assert result["batch"]["kind"] == "补充对账"
    assert result["batch"]["actual_total"] == 3_000
    assert result["batch"]["receipt_nos"] == ["RCP-2026Q1-004"]

    duplicate = reconcile.build_batch(
        cycle_id=2, receipt_nos=["RCP-2026Q1-001"]
    )
    assert duplicate["ok"] is False
    assert "不能重复计入" in duplicate["message"]


def test_receipt_from_other_quarter_cannot_enter_batch():
    result = reconcile.build_batch(cycle_id=2, receipt_nos=["RCP-2026Q2-999"])
    assert result["ok"] is False
    assert "不存在" in result["message"]

    added = reconcile.register_receipt(
        quarter="2026Q2", item="二季度耗材", amount=500,
    )
    assert added["ok"] is True
    cross_quarter = reconcile.build_batch(
        cycle_id=2, receipt_nos=[added["receipt"]["receipt_no"]],
    )
    assert cross_quarter["ok"] is False
    assert "不在本评估周期" in cross_quarter["message"]


def test_signing_records_supplement_requests_and_followup_cycle():
    result = reconcile.sign_batch(
        "DZ-2026Q1-001",
        signed_by="评估专员甲",
        supplement_items=[{
            "receipt_no": "RCP-2026Q1-004",
            "kind": "票据补审",
            "reason": "结账日迟到补充支付回执，归属原季",
        }],
    )
    assert result["ok"] is True
    batch = reconcile.get_batch("DZ-2026Q1-001")
    assert batch["status"] == "已签认"
    assert batch["actual_total"] == 20_000

    requests = result["supplement_requests"]
    assert len(requests) == 2
    kinds = {request["kind"] for request in requests}
    assert kinds == {"票据补审", "支付确认补审"}
    assert all(request["status"] == "待补" for request in requests)
    assert all(request["expense_quarter"] == "2026Q1" for request in requests)

    followup = result["followup_cycle"]
    assert followup["id"] == 2
    assert followup["status"] == "待补审"
    assert followup["pending_request_ids"] == [request["id"] for request in requests]

    evaluation = store.find("evaluation", 1)
    assert evaluation["对账批次编号"] == "DZ-2026Q1-001"
    assert evaluation["实付合计"] == 20_000
    assert evaluation["承诺金额"] == 10_000
    assert evaluation["补审状态"] == "待补审"


def test_signing_twice_or_without_signer_is_rejected():
    signed = reconcile.sign_batch("DZ-2026Q1-001", signed_by="评估专员甲")
    assert signed["ok"] is True

    again = reconcile.sign_batch("DZ-2026Q1-001", signed_by="评估专员乙")
    assert again["ok"] is False
    assert "不能重复签认" in again["message"]

    reconcile.reset()
    anonymous = reconcile.sign_batch("DZ-2026Q1-001", signed_by="  ")
    assert anonymous["ok"] is False
    assert "签认人" in anonymous["message"]


def test_supplement_request_for_listed_receipt_is_rejected():
    result = reconcile.sign_batch(
        "DZ-2026Q1-001",
        signed_by="评估专员甲",
        supplement_items=[{
            "receipt_no": "RCP-2026Q1-001",
            "reason": "重复请求同一张已入账票据",
        }],
    )
    assert result["ok"] is False
    assert "已在本批次明细内" in result["message"]


def test_supplement_request_requires_reason():
    result = reconcile.sign_batch(
        "DZ-2026Q1-001",
        signed_by="评估专员甲",
        supplement_items=[{"receipt_no": "RCP-2026Q1-004", "reason": "  "}],
    )
    assert result["ok"] is False
    assert "补审原因" in result["message"]


def test_supplement_batch_resolves_reserved_position():
    reconcile.sign_batch(
        "DZ-2026Q1-001",
        signed_by="评估专员甲",
        supplement_items=[{
            "receipt_no": "RCP-2026Q1-004",
            "reason": "结账日迟到补充支付回执，归属原季",
        }],
    )
    built = reconcile.build_batch(cycle_id=2)
    assert built["ok"] is True
    batch_no = built["batch"]["batch_no"]

    late_request = next(
        row for row in reconcile.supplements()
        if row["receipt_no"] == "RCP-2026Q1-004"
    )
    assert late_request["status"] == "已补审"
    assert late_request["resolved_batch_no"] == batch_no

    commitment_request = next(
        row for row in reconcile.supplements()
        if row["receipt_no"] == "RCP-2026Q1-003"
    )
    assert commitment_request["status"] == "待补"


def test_old_batch_recalculates_and_exports_consistently():
    detail_before = reconcile.batch_detail("DZ-2026Q1-001")
    check_before = reconcile.recalculate("DZ-2026Q1-001")
    assert check_before["consistent"] is True
    assert check_before["actual_receipt_nos"] == [
        "RCP-2026Q1-001", "RCP-2026Q1-002",
    ]

    reconcile.sign_batch("DZ-2026Q1-001", signed_by="评估专员甲")
    reconcile.build_batch(cycle_id=2)
    reconcile.register_receipt(quarter="2026Q1", item="越晚补录", amount=888)

    detail_after = reconcile.batch_detail("DZ-2026Q1-001")
    check_after = reconcile.recalculate("DZ-2026Q1-001")
    assert detail_after["batch"]["lines"] == detail_before["batch"]["lines"]
    assert detail_after["totals"] == detail_before["totals"]
    assert check_after["consistent"] is True
    assert check_after["recomputed"]["actual_total"] == 20_000

    exported = reconcile.export_csv("DZ-2026Q1-001")
    rows = list(csv.reader(io.StringIO(exported.lstrip("﻿"))))
    detail_rows = [row for row in rows if row[0] == "明细"]
    assert [row[6] for row in detail_rows] == [
        "RCP-2026Q1-001", "RCP-2026Q1-002", "RCP-2026Q1-003",
    ]
    totals = {row[0]: row for row in rows}
    assert totals["实付合计"][10] == "20000.00"
    assert totals["承诺分栏"][10] == "10000.00"
    assert totals["票据张数"][6] == "3"


def test_payment_confirmation_turns_commitment_into_actual_in_later_batch():
    reconcile.sign_batch("DZ-2026Q1-001", signed_by="评估专员甲")
    confirmed = reconcile.confirm_payment("RCP-2026Q1-003")
    assert confirmed["ok"] is True

    rebuilt = reconcile.build_batch(
        cycle_id=2, receipt_nos=["RCP-2026Q1-003"],
    )
    assert rebuilt["ok"] is True
    assert rebuilt["batch"]["actual_total"] == 10_000
    assert rebuilt["batch"]["commitment_total"] == 0

    original = reconcile.recalculate("DZ-2026Q1-001")
    assert original["stored"]["actual_total"] == 20_000
    assert original["stored"]["commitment_total"] == 10_000


def test_supplement_cycle_lists_original_quarter_batches():
    reconcile.sign_batch("DZ-2026Q1-001", signed_by="评估专员甲")
    detail = reconcile.cycle_receipts(2)
    assert detail["cycle"]["quarter"] == "2026Q2"
    assert detail["quarter"] == "2026Q1"
    assert [batch["batch_no"] for batch in detail["batches"]] == ["DZ-2026Q1-001"]
    assert [row["receipt_no"] for row in detail["supplements"]] == [
        "RCP-2026Q1-003",
    ]
    assert detail["batches"][0]["status"] == "已签认"


def test_reconcile_routes_are_registered_before_resource_router():
    from app.routers import ROUTERS, reconcile as reconcile_router

    assert ROUTERS[0] is reconcile_router
    paths = [route.path for route in reconcile_router.router.routes]
    assert "/api/reconcile/cycles" in paths
    assert "/api/reconcile/batches/{batch_no}/sign" in paths
    assert "/api/reconcile/batches/{batch_no}/export" in paths
    assert "/api/reconcile/cycles/{cycle_id}/export" in paths
