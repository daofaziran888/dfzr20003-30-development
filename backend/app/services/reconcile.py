"""资助经费分项对账：把分季费用票据合并成评审对账批次，供传承评估签认。

业务约束：
- 批次在生成时冻结明细快照；之后票据再变，旧批次按编号重新导出的合计与票据集合不变。
- 实付与未取得支付确认的承诺款分栏，承诺款不进入实付合计。
- 同一评估周期（费用季度）内，一张确认票据只能计入一次实际支出。
- 签认时可为未收齐票据登记补票请求，并在后续评估周期保留补审位置。
"""
from __future__ import annotations

import copy
import csv
import io
from datetime import datetime
from typing import Any

from app import reconcile_seed
from app.store import store

CYCLE_STATUSES = ["筹备中", "待签认", "已签认", "待补审", "补审中"]
BATCH_STATUSES = ["待签认", "已签认", "已作废"]
BATCH_KINDS = ["首次对账", "补充对账"]
SUPPLEMENT_STATUSES = ["待补", "已补审"]


def _round(amount: float) -> float:
    return round(float(amount), 2)


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class ReconcileService:
    """经费票据、评估周期和评审对账批次的内存服务。"""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._cycles: list[dict[str, Any]] = copy.deepcopy(reconcile_seed.CYCLE_SEED)
        self._receipts: list[dict[str, Any]] = copy.deepcopy(reconcile_seed.RECEIPT_SEED)
        self._batches: list[dict[str, Any]] = copy.deepcopy(reconcile_seed.BATCH_SEED)
        self._supplements: list[dict[str, Any]] = copy.deepcopy(
            reconcile_seed.SUPPLEMENT_REQUEST_SEED
        )

    # ── 基础查询 ─────────────────────────────────────────────

    def cycles(self) -> list[dict[str, Any]]:
        return [
            {**copy.deepcopy(cycle), **self._cycle_summary(cycle["id"])}
            for cycle in self._cycles
        ]

    def get_cycle(self, cycle_id: int) -> dict[str, Any] | None:
        for cycle in self._cycles:
            if int(cycle["id"]) == int(cycle_id):
                return copy.deepcopy(cycle)
        return None

    def receipts(self, quarter: str | None = None) -> list[dict[str, Any]]:
        rows = self._receipts
        if quarter:
            rows = [row for row in rows if row["quarter"] == quarter]
        return copy.deepcopy(rows)

    def batches(
        self,
        *,
        cycle_id: int | None = None,
        quarter: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        rows = self._batches
        if cycle_id is not None:
            rows = [row for row in rows if int(row["cycle_id"]) == int(cycle_id)]
        if quarter:
            rows = [row for row in rows if row["quarter"] == quarter]
        if status:
            rows = [row for row in rows if row["status"] == status]
        return [self._batch_summary(row) for row in rows]

    def supplements(
        self,
        *,
        batch_no: str | None = None,
        cycle_id: int | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        rows = self._supplements
        if batch_no:
            rows = [row for row in rows if row["batch_no"] == batch_no]
        if cycle_id is not None:
            rows = [row for row in rows if int(row["cycle_id"]) == int(cycle_id)]
        if status:
            rows = [row for row in rows if row["status"] == status]
        return copy.deepcopy(rows)

    def get_batch(self, batch_no: str) -> dict[str, Any] | None:
        for batch in self._batches:
            if batch["batch_no"] == batch_no:
                return copy.deepcopy(batch)
        return None

    # ── 单周期票据视图 ───────────────────────────────────────

    def cycle_receipts(self, cycle_id: int) -> dict[str, Any]:
        cycle = self._find_cycle(cycle_id)
        if cycle is None:
            return {"ok": False, "message": f"评估周期 {cycle_id} 不存在"}
        quarter = cycle["expense_quarter"]
        rows = []
        for receipt in self._receipts:
            if receipt["quarter"] != quarter:
                continue
            entries = self._batch_entries_for_receipt(quarter, receipt["receipt_no"])
            counted = any(
                line["counts_as_actual"]
                for _, line in entries
            )
            listed = bool(entries)
            eligible, reason = self._eligibility(receipt, entries)
            rows.append({
                **copy.deepcopy(receipt),
                "计入批次": entries[-1][0]["batch_no"] if entries else "",
                "已计实付": counted,
                "可入账": eligible,
                "不可入账原因": reason,
            })
        summary = self._receipt_summary(quarter, rows)
        return {
            "ok": True,
            "cycle": cycle,
            "quarter": quarter,
            "receipts": rows,
            "summary": summary,
            # 同费用季度的批次全都列出：补评周期要能沿用原季批次编号复算。
            "batches": self.batches(quarter=quarter),
            "supplements": [
                row for row in self.supplements()
                if row["expense_quarter"] == quarter
            ],
        }

    # ── 生成评审对账批次 ─────────────────────────────────────

    def build_batch(
        self,
        *,
        cycle_id: int,
        kind: str | None = None,
        receipt_nos: list[str] | None = None,
        created_by: str = "资助经费专员",
        note: str = "",
    ) -> dict[str, Any]:
        cycle = self._find_cycle(cycle_id)
        if cycle is None:
            return {"ok": False, "message": f"评估周期 {cycle_id} 不存在"}
        quarter = cycle["expense_quarter"]
        kind = kind or ("补充对账" if self._batches_for_quarter(quarter) else "首次对账")
        if kind not in BATCH_KINDS:
            return {"ok": False, "message": f"对账类型必须是：{'、'.join(BATCH_KINDS)}"}

        if receipt_nos:
            selected: list[dict[str, Any]] = []
            for receipt_no in dict.fromkeys(receipt_nos):
                receipt = self._find_receipt(receipt_no)
                if receipt is None:
                    return {"ok": False, "message": f"票据 {receipt_no} 不存在"}
                if receipt["quarter"] != quarter:
                    return {
                        "ok": False,
                        "message": f"票据 {receipt_no} 属于 {receipt['quarter']}，不在本评估周期 {quarter} 内",
                    }
                entries = self._batch_entries_for_receipt(quarter, receipt_no)
                if any(line["counts_as_actual"] for _, line in entries):
                    batch_no = next(
                        b["batch_no"] for b, line in entries if line["counts_as_actual"]
                    )
                    return {
                        "ok": False,
                        "message": f"票据 {receipt_no} 已在批次 {batch_no} 计入实付，同一评估周期内不能重复计入",
                    }
                if entries and not receipt["payment_confirmed"]:
                    batch_no = entries[-1][0]["batch_no"]
                    return {
                        "ok": False,
                        "message": f"票据 {receipt_no} 已在批次 {batch_no} 登记为承诺，尚未取得支付确认，不能转实付",
                    }
                if receipt["receipt_status"] != "已确认":
                    return {
                        "ok": False,
                        "message": f"票据 {receipt_no} 尚未收齐（{receipt['receipt_status']}），不能进入对账批次",
                    }
                selected.append(receipt)
        else:
            selected = [
                receipt
                for receipt in self._receipts
                if receipt["quarter"] == quarter
                and receipt["receipt_status"] == "已确认"
                and not self._batch_entries_for_receipt(quarter, receipt["receipt_no"])
            ]

        if not selected:
            return {
                "ok": False,
                "message": f"评估周期 {quarter} 没有可生成对账批次的新票据",
            }

        lines = [self._line_from_receipt(receipt) for receipt in selected]
        totals = self._totals(lines)
        batch = {
            "batch_no": self._next_batch_no(quarter),
            "quarter": quarter,
            "acceptance_no": cycle["acceptance_no"],
            "evaluation_id": cycle.get("evaluation_id"),
            "cycle_id": cycle["id"],
            "kind": kind,
            "status": "待签认",
            "created_at": _now(),
            "created_by": created_by,
            "note": note,
            "parent_batch_no": self._latest_batch_no(quarter),
            "lines": lines,
            "supplement_request_ids": [],
            "signed_at": None,
            "signed_by": None,
            **totals,
        }
        self._batches.append(batch)
        if cycle["status"] in ("筹备中", "待补审"):
            cycle["status"] = "补审中"
        # 补审批次一生成，之前为该季票据预留的补审位置即视为已受理。
        for line in lines:
            for request in self._open_supplements(quarter):
                if request.get("receipt_no") == line["receipt_no"]:
                    request["status"] = "已补审"
                    request["resolved_batch_no"] = batch["batch_no"]
                    request["resolved_at"] = _now()
        return {
            "ok": True,
            "message": f"已生成评审对账批次 {batch['batch_no']}，共 {len(lines)} 张票据",
            "batch": self._batch_summary(batch),
        }

    # ── 传承评估签认 + 补票请求 ──────────────────────────────

    def sign_batch(
        self,
        batch_no: str,
        *,
        signed_by: str,
        note: str = "",
        supplement_items: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        batch = self._find_batch(batch_no)
        if batch is None:
            return {"ok": False, "message": f"评审对账批次 {batch_no} 不存在"}
        if batch["status"] == "已签认":
            return {"ok": False, "message": f"批次 {batch_no} 已签认，不能重复签认"}
        if batch["status"] == "已作废":
            return {"ok": False, "message": f"批次 {batch_no} 已作废，不能签认"}
        signed_by = (signed_by or "").strip()
        if not signed_by:
            return {"ok": False, "message": "签认人不能为空"}

        cycle = self._find_cycle(batch["cycle_id"])
        quarter = batch["quarter"]
        requests: list[dict[str, Any]] = []
        explicit_receipts: set[str] = set()

        for item in supplement_items or []:
            reason = str(item.get("reason") or "").strip()
            if not reason:
                return {"ok": False, "message": "补票请求必须填写补审原因"}
            receipt_no = str(item.get("receipt_no") or "").strip() or None
            receipt = None
            if receipt_no:
                receipt = self._find_receipt(receipt_no)
                if receipt is None:
                    return {"ok": False, "message": f"补票请求引用的票据 {receipt_no} 不存在"}
                if receipt["quarter"] != quarter:
                    return {
                        "ok": False,
                        "message": f"票据 {receipt_no} 属于 {receipt['quarter']}，不能挂到 {quarter} 的批次补审",
                    }
                if any(line["receipt_no"] == receipt_no for line in batch["lines"]):
                    return {
                        "ok": False,
                        "message": f"票据 {receipt_no} 已在本批次明细内，无需另提补票请求",
                    }
                explicit_receipts.add(receipt_no)
            requests.append({
                "receipt_no": receipt_no,
                "kind": str(item.get("kind") or "票据补审"),
                "reason": reason,
                "amount": _round(receipt["amount"]) if receipt else _round(float(item.get("amount") or 0)),
            })

        # 批次内尚未形成实付的票据自动保留补审位置。
        for line in batch["lines"]:
            if line["counts_as_actual"]:
                continue
            if line["receipt_no"] in explicit_receipts:
                continue
            if line["receipt_status"] != "已确认":
                kind = "票据补审"
                reason = f"票据未收齐（{line['receipt_status']}）：{line['item']}"
            else:
                kind = "支付确认补审"
                reason = f"未取得支付确认的承诺款：{line['item']}"
            requests.append({
                "receipt_no": line["receipt_no"],
                "kind": kind,
                "reason": reason,
                "amount": line["amount"],
            })

        followup = self._followup_cycle(batch)
        request_rows = []
        for request in requests:
            row = {
                "id": self._next_supplement_id(),
                "batch_no": batch_no,
                "cycle_id": followup["id"] if followup else batch["cycle_id"],
                "source_cycle_id": batch["cycle_id"],
                "expense_quarter": quarter,
                "receipt_no": request["receipt_no"],
                "kind": request["kind"],
                "reason": request["reason"],
                "amount": request["amount"],
                "status": "待补",
                "created_at": _now(),
                "resolved_batch_no": None,
                "resolved_at": None,
            }
            self._supplements.append(row)
            request_rows.append(copy.deepcopy(row))

        batch["status"] = "已签认"
        batch["signed_by"] = signed_by
        batch["signed_at"] = _now()
        batch["sign_note"] = note
        batch["supplement_request_ids"] = [row["id"] for row in request_rows]

        if cycle is not None:
            cycle["status"] = "已签认"
            cycle["signed_at"] = batch["signed_at"]
            cycle["signed_by"] = signed_by
        if followup is not None and request_rows:
            followup["status"] = "待补审"
            followup["pending_request_ids"] = [row["id"] for row in request_rows]
            batch["followup_cycle_id"] = followup["id"]

        self._sync_evaluation(batch, request_rows)

        return {
            "ok": True,
            "message": f"批次 {batch_no} 已签认，实付合计 {batch['actual_total']:.2f} 元，待补事项 {len(request_rows)} 项",
            "batch": self._batch_summary(batch),
            "supplement_requests": request_rows,
            "followup_cycle": copy.deepcopy(followup) if followup else None,
        }

    # ── 旧批次复算与导出 ─────────────────────────────────────

    def recalculate(self, batch_no: str) -> dict[str, Any]:
        batch = self._find_batch(batch_no)
        if batch is None:
            return {"ok": False, "message": f"评审对账批次 {batch_no} 不存在"}
        recomputed = self._totals(batch["lines"])
        stored = {
            "actual_total": batch["actual_total"],
            "commitment_total": batch["commitment_total"],
            "pending_total": batch["pending_total"],
        }
        consistent = all(
            _round(stored[key]) == _round(recomputed[key]) for key in stored
        )
        return {
            "ok": True,
            "batch_no": batch_no,
            "line_count": len(batch["lines"]),
            "stored": stored,
            "recomputed": recomputed,
            "consistent": consistent,
            "actual_receipt_nos": [
                line["receipt_no"] for line in batch["lines"] if line["counts_as_actual"]
            ],
            "receipt_nos": [line["receipt_no"] for line in batch["lines"]],
        }

    def batch_detail(self, batch_no: str) -> dict[str, Any]:
        batch = self._find_batch(batch_no)
        if batch is None:
            return {"ok": False, "message": f"评审对账批次 {batch_no} 不存在"}
        return {
            "ok": True,
            "batch": copy.deepcopy(batch),
            "totals": self._totals(batch["lines"]),
            "supplements": self.supplements(batch_no=batch_no),
        }

    def export_csv(self, batch_no: str) -> str | None:
        batch = self._find_batch(batch_no)
        if batch is None:
            return None
        output = io.StringIO()
        output.write("﻿")
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow([
            "行类型", "批次编号", "对账类型", "评估受理号", "费用季度", "批次状态",
            "票据编号", "费用项目", "款项性质", "计入实付", "金额（元）",
            "支付确认", "支付日期", "票据状态", "备注",
        ])
        for line in batch["lines"]:
            writer.writerow(self._csv_values([
                "明细", batch["batch_no"], batch["kind"], batch["acceptance_no"],
                batch["quarter"], batch["status"], line["receipt_no"], line["item"],
                line["nature"], "是" if line["counts_as_actual"] else "否",
                f"{line['amount']:.2f}", "是" if line["payment_confirmed"] else "否",
                line["payment_date"], line["receipt_status"], line["note"],
            ]))
        writer.writerow(self._csv_values([
            "实付合计", batch["batch_no"], batch["kind"], batch["acceptance_no"],
            batch["quarter"], batch["status"], "", "", "", "",
            f"{batch['actual_total']:.2f}", "", "", "", "仅统计已取得支付确认的票据",
        ]))
        writer.writerow(self._csv_values([
            "承诺分栏", batch["batch_no"], batch["kind"], batch["acceptance_no"],
            batch["quarter"], batch["status"], "", "", "承诺", "",
            f"{batch['commitment_total']:.2f}", "否", "", "",
            "未取得支付确认，不计入实付合计",
        ]))
        writer.writerow(self._csv_values([
            "待补票据", batch["batch_no"], batch["kind"], batch["acceptance_no"],
            batch["quarter"], batch["status"], "", "", "", "",
            f"{batch['pending_total']:.2f}", "", "", "", "票据未收齐，保留后续补审位置",
        ]))
        writer.writerow(self._csv_values([
            "票据张数", batch["batch_no"], batch["kind"], batch["acceptance_no"],
            batch["quarter"], batch["status"], f"{len(batch['lines'])}", "", "", "",
            "", "", "", "", "",
        ]))
        signed = (
            f"签认人 {batch['signed_by']}，签认时间 {batch['signed_at']}"
            if batch["signed_at"] else "尚未签认"
        )
        writer.writerow(self._csv_values([
            "批次信息", batch["batch_no"], batch["kind"], batch["acceptance_no"],
            batch["quarter"], batch["status"], "", "", "", "", "", "", "", "",
            f"{signed}；生成人 {batch['created_by']}，生成时间 {batch['created_at']}",
        ]))
        return output.getvalue()

    # ── 票据登记与支付确认 ───────────────────────────────────

    def register_receipt(
        self,
        *,
        quarter: str,
        item: str,
        amount: float,
        nature: str = "实付",
        payment_confirmed: bool = True,
        receipt_status: str = "已确认",
        payment_date: str = "",
        receipt_no: str | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        quarter = (quarter or "").strip()
        item = (item or "").strip()
        if not quarter:
            return {"ok": False, "message": "费用季度不能为空"}
        if not item:
            return {"ok": False, "message": "费用项目不能为空"}
        if amount <= 0:
            return {"ok": False, "message": "票据金额必须大于 0"}
        if nature not in ("实付", "承诺"):
            return {"ok": False, "message": "款项性质必须是「实付」或「承诺」"}
        if receipt_no:
            if self._find_receipt(receipt_no) is not None:
                return {"ok": False, "message": f"票据编号 {receipt_no} 已存在"}
        else:
            receipt_no = self._next_receipt_no(quarter)
        if nature == "承诺":
            payment_confirmed = False
        receipt = {
            "id": max((int(row["id"]) for row in self._receipts), default=0) + 1,
            "receipt_no": receipt_no,
            "quarter": quarter,
            "item": item,
            "nature": nature,
            "amount": _round(amount),
            "payment_confirmed": bool(payment_confirmed),
            "receipt_status": receipt_status,
            "payment_date": payment_date,
            "registered_at": _now(),
            "note": note,
            "batch_no": None,
        }
        self._receipts.append(receipt)
        return {
            "ok": True,
            "message": f"票据 {receipt_no} 已登记，等下次生成对账批次时纳入",
            "receipt": copy.deepcopy(receipt),
        }

    def confirm_payment(self, receipt_no: str) -> dict[str, Any]:
        receipt = self._find_receipt(receipt_no)
        if receipt is None:
            return {"ok": False, "message": f"票据 {receipt_no} 不存在"}
        if receipt["nature"] == "承诺":
            receipt["nature"] = "实付"
        receipt["payment_confirmed"] = True
        if not receipt.get("payment_date"):
            receipt["payment_date"] = datetime.now().date().isoformat()
        return {
            "ok": True,
            "message": f"票据 {receipt_no} 已取得支付确认，可补审转入实付",
            "receipt": copy.deepcopy(receipt),
        }

    # ── 内部工具 ─────────────────────────────────────────────

    def _find_cycle(self, cycle_id: int) -> dict[str, Any] | None:
        for cycle in self._cycles:
            if int(cycle["id"]) == int(cycle_id):
                return cycle
        return None

    def _find_receipt(self, receipt_no: str) -> dict[str, Any] | None:
        for receipt in self._receipts:
            if receipt["receipt_no"] == receipt_no:
                return receipt
        return None

    def _find_batch(self, batch_no: str) -> dict[str, Any] | None:
        for batch in self._batches:
            if batch["batch_no"] == batch_no:
                return batch
        return None

    def _batches_for_quarter(self, quarter: str) -> list[dict[str, Any]]:
        return [batch for batch in self._batches if batch["quarter"] == quarter]

    def _latest_batch_no(self, quarter: str) -> str | None:
        rows = self._batches_for_quarter(quarter)
        return rows[-1]["batch_no"] if rows else None

    def _batch_entries_for_receipt(
        self, quarter: str, receipt_no: str
    ) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        entries = []
        for batch in self._batches_for_quarter(quarter):
            if batch["status"] == "已作废":
                continue
            for line in batch["lines"]:
                if line["receipt_no"] == receipt_no:
                    entries.append((batch, line))
        return entries

    def _eligibility(
        self,
        receipt: dict[str, Any],
        entries: list[tuple[dict[str, Any], dict[str, Any]]],
    ) -> tuple[bool, str]:
        if receipt["receipt_status"] != "已确认":
            return False, f"票据{receipt['receipt_status']}"
        if any(line["counts_as_actual"] for _, line in entries):
            return False, "已计入实付"
        if entries:
            if receipt["payment_confirmed"]:
                return True, "原以承诺登记，取得支付确认后可补审转实付"
            return False, f"已在批次 {entries[-1][0]['batch_no']} 登记为承诺"
        return True, ""

    def _line_from_receipt(self, receipt: dict[str, Any]) -> dict[str, Any]:
        counts_as_actual = bool(receipt["payment_confirmed"]) and receipt["receipt_status"] == "已确认"
        return {
            "receipt_no": receipt["receipt_no"],
            "item": receipt["item"],
            "nature": receipt["nature"],
            "counts_as_actual": counts_as_actual,
            "amount": _round(receipt["amount"]),
            "payment_confirmed": bool(receipt["payment_confirmed"]),
            "payment_date": receipt.get("payment_date", ""),
            "receipt_status": receipt["receipt_status"],
            "note": receipt.get("note", ""),
        }

    def _totals(self, lines: list[dict[str, Any]]) -> dict[str, float]:
        actual = sum(line["amount"] for line in lines if line["counts_as_actual"])
        commitment = sum(
            line["amount"]
            for line in lines
            if line["nature"] == "承诺" and not line["counts_as_actual"]
        )
        pending = sum(
            line["amount"] for line in lines if line["receipt_status"] != "已确认"
        )
        return {
            "actual_total": _round(actual),
            "commitment_total": _round(commitment),
            "pending_total": _round(pending),
        }

    def _batch_summary(self, batch: dict[str, Any]) -> dict[str, Any]:
        return {
            "batch_no": batch["batch_no"],
            "quarter": batch["quarter"],
            "acceptance_no": batch["acceptance_no"],
            "evaluation_id": batch.get("evaluation_id"),
            "cycle_id": batch["cycle_id"],
            "kind": batch["kind"],
            "status": batch["status"],
            "created_at": batch["created_at"],
            "created_by": batch["created_by"],
            "parent_batch_no": batch.get("parent_batch_no"),
            "actual_total": batch["actual_total"],
            "commitment_total": batch["commitment_total"],
            "pending_total": batch["pending_total"],
            "receipt_count": len(batch["lines"]),
            "receipt_nos": [line["receipt_no"] for line in batch["lines"]],
            "signed_at": batch.get("signed_at"),
            "signed_by": batch.get("signed_by"),
            "supplement_count": len(batch.get("supplement_request_ids", [])),
        }

    def _cycle_summary(self, cycle_id: int) -> dict[str, Any]:
        cycle = self._find_cycle(cycle_id)
        quarter = cycle["expense_quarter"]
        quarter_batches = [
            batch for batch in self._batches_for_quarter(quarter)
            if batch["status"] != "已作废"
        ]
        receipt_rows = [r for r in self._receipts if r["quarter"] == quarter]
        confirmed = [
            r for r in receipt_rows
            if r["payment_confirmed"] and r["receipt_status"] == "已确认"
        ]
        commitments = [
            r for r in receipt_rows
            if r["nature"] == "承诺" and not r["payment_confirmed"]
        ]
        return {
            "batch_count": len(quarter_batches),
            "latest_batch_no": quarter_batches[-1]["batch_no"] if quarter_batches else None,
            "batched_actual_total": _round(
                sum(batch["actual_total"] for batch in quarter_batches)
            ),
            "receipt_actual_total": _round(sum(r["amount"] for r in confirmed)),
            "receipt_commitment_total": _round(sum(r["amount"] for r in commitments)),
            "unbatched_receipt_nos": [
                r["receipt_no"] for r in receipt_rows
                if r["receipt_status"] == "已确认"
                and not any(
                    line["receipt_no"] == r["receipt_no"]
                    for batch in quarter_batches
                    for line in batch["lines"]
                )
            ],
        }

    def _receipt_summary(
        self, quarter: str, rows: list[dict[str, Any]]
    ) -> dict[str, Any]:
        return {
            "receipt_count": len(rows),
            "actual_total": _round(sum(
                r["amount"] for r in rows
                if r["payment_confirmed"] and r["receipt_status"] == "已确认"
            )),
            "commitment_total": _round(sum(
                r["amount"] for r in rows
                if r["nature"] == "承诺" and not r["payment_confirmed"]
            )),
            "pending_total": _round(sum(
                r["amount"] for r in rows if r["receipt_status"] != "已确认"
            )),
            "eligible_total": _round(sum(r["amount"] for r in rows if r["可入账"])),
            "unbatched_receipt_nos": [
                r["receipt_no"] for r in rows if not r["计入批次"]
            ],
        }

    def _next_receipt_no(self, quarter: str) -> str:
        prefix = f"RCP-{quarter}-"
        used = [
            int(row["receipt_no"].rsplit("-", 1)[-1])
            for row in self._receipts
            if row["receipt_no"].startswith(prefix)
            and row["receipt_no"].rsplit("-", 1)[-1].isdigit()
        ]
        return f"{prefix}{max(used, default=0) + 1:03d}"

    def _next_batch_no(self, quarter: str) -> str:
        prefix = f"DZ-{quarter}-"
        used = [
            int(batch["batch_no"].rsplit("-", 1)[-1])
            for batch in self._batches
            if batch["batch_no"].startswith(prefix)
            and batch["batch_no"].rsplit("-", 1)[-1].isdigit()
        ]
        return f"{prefix}{max(used, default=0) + 1:03d}"

    def _next_supplement_id(self) -> int:
        return max((int(row["id"]) for row in self._supplements), default=0) + 1

    def _open_supplements(self, quarter: str) -> list[dict[str, Any]]:
        return [
            row for row in self._supplements
            if row["expense_quarter"] == quarter and row["status"] == "待补"
        ]

    def _followup_cycle(self, batch: dict[str, Any]) -> dict[str, Any] | None:
        for cycle in self._cycles:
            if int(cycle["id"]) == int(batch["cycle_id"]):
                continue
            if cycle.get("source_cycle_id") == batch["cycle_id"]:
                return cycle
            if (
                cycle["expense_quarter"] == batch["quarter"]
                and cycle["id"] > batch["cycle_id"]
            ):
                return cycle
        return None

    def _sync_evaluation(
        self, batch: dict[str, Any], requests: list[dict[str, Any]]
    ) -> None:
        evaluation_id = batch.get("evaluation_id")
        if not evaluation_id:
            return
        entry = store.find("evaluation", int(evaluation_id))
        if entry is None:
            return
        entry["对账批次编号"] = batch["batch_no"]
        entry["实付合计"] = batch["actual_total"]
        entry["承诺金额"] = batch["commitment_total"]
        entry["待补事项"] = len(requests)
        entry["签认状态"] = "已签认"
        entry["签认人"] = batch["signed_by"]
        entry["签认时间"] = batch["signed_at"]
        if batch["pending_total"] or requests:
            entry["补审状态"] = "待补审"

    @staticmethod
    def _csv_values(values: list[Any]) -> list[Any]:
        cleaned = []
        for value in values:
            text = "" if value is None else str(value)
            if text.startswith(("=", "+", "-", "@")):
                text = "'" + text
            cleaned.append(text)
        return cleaned


reconcile = ReconcileService()
