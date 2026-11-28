"""分项对账路由：经费票据 → 评审对账批次 → 传承评估签认。

固定前缀 /api/reconcile 必须先于资源路由 /api/{module} 注册。
"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.services.reconcile import reconcile

router = APIRouter(prefix="/api/reconcile", tags=["经费分项对账"])


class BatchPayload(BaseModel):
    cycle_id: int
    kind: str | None = None
    receipt_nos: list[str] | None = None
    created_by: str = "资助经费专员"
    note: str = ""


class SupplementItem(BaseModel):
    receipt_no: str | None = None
    kind: str = "票据补审"
    reason: str
    amount: float = 0


class SignPayload(BaseModel):
    signed_by: str
    note: str = ""
    supplement_items: list[SupplementItem] = Field(default_factory=list)


class ReceiptPayload(BaseModel):
    quarter: str
    item: str
    nature: str = "实付"
    amount: float
    payment_confirmed: bool = True
    receipt_status: str = "已确认"
    payment_date: str = ""
    receipt_no: str | None = None
    note: str = ""


def _csv_response(content: str, filename: str) -> StreamingResponse:
    return StreamingResponse(
        iter([content]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/cycles")
def list_cycles() -> dict[str, Any]:
    return {"items": reconcile.cycles()}


@router.get("/cycles/{cycle_id}/receipts")
def cycle_receipts(cycle_id: int) -> dict[str, Any]:
    result = reconcile.cycle_receipts(cycle_id)
    if not result["ok"]:
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.get("/cycles/{cycle_id}/export")
def export_cycle_receipts(cycle_id: int) -> StreamingResponse:
    result = reconcile.cycle_receipts(cycle_id)
    if not result["ok"]:
        raise HTTPException(status_code=404, detail=result["message"])
    output = io.StringIO()
    output.write("﻿")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow([
        "费用季度", "票据编号", "费用项目", "款项性质", "金额（元）",
        "支付确认", "支付日期", "票据状态", "已计入批次", "已计实付",
        "可否入账", "不可入账原因", "备注",
    ])
    for row in result["receipts"]:
        values = [
            row["quarter"], row["receipt_no"], row["item"], row["nature"],
            f"{row['amount']:.2f}", "是" if row["payment_confirmed"] else "否",
            row["payment_date"], row["receipt_status"], row["计入批次"],
            "是" if row["已计实付"] else "否", "是" if row["可入账"] else "否",
            row["不可入账原因"], row["note"],
        ]
        writer.writerow([
            "'" + str(value) if str(value or "").startswith(("=", "+", "-", "@")) else value
            for value in values
        ])
    summary = result["summary"]
    writer.writerow([])
    writer.writerow(["实付合计（元）", f"{summary['actual_total']:.2f}"])
    writer.writerow(["承诺分栏（元）", f"{summary['commitment_total']:.2f}"])
    writer.writerow(["待补票据金额（元）", f"{summary['pending_total']:.2f}"])
    writer.writerow(["票据张数", summary["receipt_count"]])
    return _csv_response(output.getvalue(), f"receipts-{result['quarter']}.csv")


@router.get("/batches")
def list_batches(
    cycle_id: int | None = Query(default=None),
    quarter: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    return {"items": reconcile.batches(cycle_id=cycle_id, quarter=quarter, status=status)}


@router.post("/batches")
def build_batch(payload: BatchPayload) -> dict[str, Any]:
    result = reconcile.build_batch(
        cycle_id=payload.cycle_id,
        kind=payload.kind,
        receipt_nos=payload.receipt_nos,
        created_by=payload.created_by,
        note=payload.note,
    )
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result["message"])
    return result


@router.get("/batches/{batch_no}")
def batch_detail(batch_no: str) -> dict[str, Any]:
    result = reconcile.batch_detail(batch_no)
    if not result["ok"]:
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.get("/batches/{batch_no}/recalculate")
def recalculate_batch(batch_no: str) -> dict[str, Any]:
    result = reconcile.recalculate(batch_no)
    if not result["ok"]:
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.get("/batches/{batch_no}/export")
def export_batch(batch_no: str) -> StreamingResponse:
    content = reconcile.export_csv(batch_no)
    if content is None:
        raise HTTPException(status_code=404, detail=f"评审对账批次 {batch_no} 不存在")
    return _csv_response(content, f"{batch_no}.csv")


@router.post("/batches/{batch_no}/sign")
def sign_batch(batch_no: str, payload: SignPayload) -> dict[str, Any]:
    result = reconcile.sign_batch(
        batch_no,
        signed_by=payload.signed_by,
        note=payload.note,
        supplement_items=[item.model_dump() for item in payload.supplement_items],
    )
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result["message"])
    return result


@router.get("/receipts")
def list_receipts(quarter: str | None = Query(default=None)) -> dict[str, Any]:
    return {"items": reconcile.receipts(quarter=quarter)}


@router.post("/receipts")
def register_receipt(payload: ReceiptPayload) -> dict[str, Any]:
    result = reconcile.register_receipt(
        quarter=payload.quarter,
        item=payload.item,
        nature=payload.nature,
        amount=payload.amount,
        payment_confirmed=payload.payment_confirmed,
        receipt_status=payload.receipt_status,
        payment_date=payload.payment_date,
        receipt_no=payload.receipt_no,
        note=payload.note,
    )
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result["message"])
    return result


@router.post("/receipts/{receipt_no}/payment-confirmation")
def confirm_payment(receipt_no: str) -> dict[str, Any]:
    result = reconcile.confirm_payment(receipt_no)
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result["message"])
    return result


@router.get("/supplements")
def list_supplements(
    batch_no: str | None = Query(default=None),
    cycle_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    return {
        "items": reconcile.supplements(
            batch_no=batch_no, cycle_id=cycle_id, status=status)
    }
