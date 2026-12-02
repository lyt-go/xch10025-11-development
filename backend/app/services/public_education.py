"""公众宣教领域服务：L3链终点(巡护→威胁评估→公众宣教)。宣教内容需依托威胁评估数据。

发布环节新增「宣教发布交接」：原发布负责人甲把正式稿送对外宣教栏后可交接给乙；
乙凭仍有效的已签发评估继续发布，并可查看发布交接回执。领域逻辑集中在
app.services.education_flow，本服务负责通用登记/动作分派与旧动作兼容。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.education_flow import (
    FLOW_MODULES,
    create_handover_core,
    direct_publish_core,
    submit_to_column_core,
)
from app.store import store


class PublicEducationService(BaseModuleService):
    MODULE = "public_education"
    ENTITY = "宣教资料"
    LIST_FIELDS = [
        "资料名称", "宣教主题", "目标受众", "资料形式", "发布日期", "制作人",
        "使用次数", "备注说明", "原稿编号", "采用评估编号",
    ]
    REQUIRED_FIELDS = ["资料名称", "宣教主题", "目标受众"]
    STATUS_ORDER = ["制作中", "发布中", "已发布", "已下架", "待更新"]
    # 提交送栏进入「发布中」（等待对外宣教栏接收反馈）；其余为原有状态流转。
    ACTION_RULES = {
        "发布资料": "已发布",
        "提交送栏": "发布中",
        "下架资料": "已下架",
        "更新内容": "待更新",
    }
    NEGATIVE_ACTIONS = []

    def run_action(
        self,
        entry_id: int,
        action: str,
        *,
        operator: str = "",
        extra: dict[str, Any] | None = None,
        remark: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        # 交接流程跨多个台账，使用多集合事务保证交接单/发布单/回执同生共死。
        with store.work(*FLOW_MODULES):
            return self._run_action(
                entry_id, action, operator=operator, extra=extra or {}, remark=remark
            )

    def _run_action(
        self,
        entry_id: int,
        action: str,
        *,
        operator: str = "",
        extra: dict[str, Any] | None = None,
        remark: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"

        # 新增：发起宣教发布交接（需要 to_owner，经 values 传入）。
        if action == "发起交接":
            ok, message, data = create_handover_core(
                entry_id,
                from_owner=str(extra.get("from_owner") or operator
                              or entry.get("publish_owner") or entry.get("制作人") or ""),
                to_owner=str(extra.get("to_owner") or extra.get("to") or ""),
                note=str(extra.get("note") or remark or ""),
                operator=operator,
            )
            if not ok:
                return None, message
            return (data or {}).get("material") or entry, message

        # 新增：甲把正式稿送对外宣教栏（异步等待栏目接收反馈）。
        if action == "提交送栏":
            ok, message, data = submit_to_column_core(
                entry_id,
                operator=operator,
                basis_assessment_id=extra.get("basis_assessment_id") or extra.get("采用评估编号"),
                note=str(extra.get("note") or remark or ""),
            )
            if not ok:
                return None, message
            return (data or {}).get("material") or entry, message

        # 兼容旧动作：核验有效已签发评估后同步发布，并落同一套可用回执凭据。
        if action == "发布资料":
            ok, message, data = direct_publish_core(
                entry_id,
                operator=operator,
                basis_assessment_id=extra.get("basis_assessment_id") or extra.get("采用评估编号"),
            )
            if not ok:
                return None, message
            return (data or {}).get("material") or entry, message

        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "下架资料":
            usage = str(entry.get("使用次数", "0"))
            if usage.isdigit() and int(usage) > 10000:
                return None, f"该资料使用次数{usage}较高，下架前请确认对公众影响"

        entry["status"] = target
        entry["pending"] = target not in ("已发布", "已下架")
        entry["abnormal"] = target == "待更新"
        return entry, f"{self.ENTITY}已{action}"

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if not str(values.get(f, "")).strip()]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        # 原稿编号在登记时即生成，作为对外宣教栏交付核对的锚点。
        if not str(entry.get("原稿编号") or "").strip():
            entry["原稿编号"] = f"JY2026{entry['id']:04d}"
        entry.setdefault("采用版本", 0)
        entry.setdefault("publish_owner", str(values.get("制作人") or ""))
        entry.setdefault("previous_owner", "")
        entry.setdefault("handover_id", None)
        entry.setdefault("handover_no", "")
        entry.setdefault("publish_state", self.STATUS_ORDER[0])
        entry.setdefault("receipt_id", None)
        entry.setdefault("发布办理人", "")
        entry.setdefault("复核状态", "")
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []
