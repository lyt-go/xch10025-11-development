"""威胁评估领域服务：L3链中间节点(巡护→威胁评估→公众宣教)。评估结论必须基于巡护记录数据。
跨模块约束：评估对象→patrol_record(巡护路线关联)或→species_register。

签发记录带版本号：首次签发 v1，「申请更新→受理更正→重新签发」后版本递增。
公众宣教资料显式引用某份签发记录的某个版本；受理更正时只把采用该版的资料
纳入复核（见 app.services.education_flow.accept_correction_core）。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.education_flow import FLOW_MODULES, accept_correction_core, now_str
from app.store import store


class ThreatAssessmentService(BaseModuleService):
    MODULE = "threat_assessment"
    ENTITY = "评估报告"
    LIST_FIELDS = ["评估对象", "威胁类别", "威胁程度", "影响范围", "缓解建议", "评估人", "评估日期", "备注说明"]
    REQUIRED_FIELDS = ["评估对象", "威胁类别", "威胁程度"]
    STATUS_ORDER = ["待评估", "评估中", "已签发", "需更新"]
    ACTION_RULES = {
        "开始评估": "评估中",
        "签发报告": "已签发",
        "申请更新": "需更新",
        "受理更正": "评估中",
    }
    NEGATIVE_ACTIONS = ["申请更新"]

    ACTION_HOLD = {
        "action": "签发报告",
        "source": "patrol_record",
        "match_field": "威胁类型",
        "source_status": "待填写",
        "message": "该威胁类别的巡护日志尚未提交完成，请先获取巡护数据后再签发评估报告",
    }

    def run_action(
        self,
        entry_id: int,
        action: str,
        *,
        operator: str = "",
        extra: dict[str, Any] | None = None,
        remark: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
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
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        target_obj = str(entry.get("评估对象", ""))
        threat_type = str(entry.get("威胁类别", ""))
        severity = str(entry.get("威胁程度", ""))
        actor = operator or str(entry.get("评估人") or "评估员")

        if action == "开始评估":
            if not entry.get("评估日期"):
                return None, "请先填写评估日期"
            if severity == "未知":
                entry["备注说明"] = str(entry.get("备注说明", "")) + "（需巡护数据支撑以确定威胁程度）"
            entry.setdefault("events", []).append(
                {"at": now_str(), "actor": actor, "action": "开始评估", "detail": "评估开始"})

        if action == "签发报告":
            if not str(entry.get("缓解建议", "")).strip():
                return None, "请先填写缓解建议"
            # 检查巡护记录中是否有对应威胁类型的已审阅记录
            patrol_rows = store.rows("patrol_record")
            supporting_patrols = [p for p in patrol_rows
                                  if threat_type in str(p.get("威胁类型", ""))
                                  and p.get("status") == "已审阅"]
            if not supporting_patrols:
                return None, f"威胁类别「{threat_type}」暂无已审阅的巡护记录支撑，请先完成巡护数据审阅"
            if severity == "高" and len(supporting_patrols) < 2:
                return None, "高威胁评估需要至少2条已审阅巡护记录，当前不满足"

            previous_version = int(entry.get("version") or (1 if entry.get("status") == "已签发" else 0))
            entry["version"] = previous_version + 1
            entry.setdefault("events", []).append({
                "at": now_str(), "actor": actor, "action": "签发报告",
                "detail": f"签发版本 v{entry['version']}"
                          + ("（需更新/更正后重新签发，旧版本引用凭据保留不变）" if previous_version >= 1 else "（首次签发）"),
            })

        if action == "申请更新":
            entry.setdefault("events", []).append({
                "at": now_str(), "actor": actor, "action": "申请更新",
                "detail": str(remark or extra.get("note") or "支撑评估申请更新；未发布稿件不得再凭该版发布"),
            })

        if action == "受理更正":
            # 受理更正并触发按版本限定的引用复核 sweep（在同一事务内）。
            # core 直接改写的就是本事务内的同一评估记录对象（含状态/更正批次/事件）。
            ok, message, _data = accept_correction_core(
                entry_id, operator=actor, note=str(extra.get("note") or remark or ""))
            if not ok:
                return None, message
            entry["status"] = target
            entry["pending"] = True
            entry["abnormal"] = severity == "高"
            return entry, message

        entry["status"] = target
        entry["pending"] = target not in ("已签发", "需更新")
        entry["abnormal"] = target == "需更新" or severity == "高"
        return entry, f"{self.ENTITY}已{action}"

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if not str(values.get(f, "")).strip()]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        entry["version"] = 0
        entry["corrections"] = []
        entry["events"] = []
        rows.append(entry)
        return entry, []
