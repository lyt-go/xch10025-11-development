"""宣教发布交接领域流程。

把「公众宣教资料 → 对外宣教栏 → 工作台回执」这条发布链补齐为可交接、可核对、
可追溯的闭环：

- 甲（原发布负责人）把正式稿送对外宣教栏，生成发布单与原稿编号；
- 甲发起「宣教发布交接」给乙，交接即时生效，甲不能再就同一稿件发起发布；
- 乙在交接台凭交接单继续发出，系统同时核对两道闸门：
  1. 支撑的威胁评估必须仍是「已签发」的有效版本（变为需更新即阻断）；
  2. 对外宣教栏不得已经收下同一原稿（按原稿编号核对栏目交付台账，防止重复送出）；
- 栏目收件与工作台反馈是两个动作：栏目可以收下但暂不反馈；反馈后才生成
  同一稿件本次发布唯一的「可用回执」，回执永久保留实际办理人、依据签发版本
  与发布内容快照；
- 威胁评估记录版本化，宣教资料显式引用某份签发记录的某个版本；评估受理更正
  时只把采用该版的资料纳入复核，同主题引用其他报告的资料保持原状态；
  评估员可从威胁评估页关联资料并登记「需复核 / 可维持」结论。

所有台账都存放在 app.store 的 SQLite modules 表中，与通用模块同一套持久化。
"""
from __future__ import annotations

import contextlib
import re
from datetime import datetime
from typing import Any

from app.store import store

# 一次交接流程可能读写的全部集合（多集合事务据此一次性装载/提交）。
FLOW_MODULES = [
    "public_education",
    "threat_assessment",
    "publish_orders",
    "publish_handovers",
    "column_deliveries",
    "publish_receipts",
    "assessment_citations",
    "assessment_reviews",
]

COLUMN_NAME = "对外宣教栏"

# 宣教主题 → 威胁类别关键词（与公众宣教旧校验保持一致）。
THEME_KEYWORDS = {
    "迁徙生态": "迁徙",
    "濒危物种": "物种",
    "濒危物种保护": "物种",
    "湿地保护": "湿地",
    "人兽冲突": "冲突",
    "人兽冲突缓解": "冲突",
    "非法贸易抵制": "盗猎",
}

REVIEW_CONCLUSIONS = ("需复核", "可维持")


# ─────────────────────────── 基础辅助 ───────────────────────────

def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def add_event(events: list[dict[str, Any]], actor: str, action: str, detail: str) -> None:
    events.append({"at": now_str(), "actor": actor or "系统", "action": action, "detail": detail})


def manuscript_no_of(material: dict[str, Any]) -> str:
    """原稿编号：稳定、可被栏目交付详情核对。缺失时按资料 id 补编并回写。"""
    ms = str(material.get("原稿编号") or "").strip()
    if not ms:
        ms = f"JY2026{int(material['id']):04d}"
        material["原稿编号"] = ms
    return ms


def content_snapshot(material: dict[str, Any]) -> dict[str, Any]:
    return {
        "资料名称": material.get("资料名称", ""),
        "宣教主题": material.get("宣教主题", ""),
        "目标受众": material.get("目标受众", ""),
        "资料形式": material.get("资料形式", ""),
        "发布日期": material.get("发布日期", ""),
        "制作人": material.get("制作人", ""),
        "原稿编号": manuscript_no_of(material),
    }


def assessment_version(ta: dict[str, Any]) -> int:
    version = ta.get("version")
    if version:
        return int(version)
    return 1 if ta.get("status") == "已签发" else 0


def basis_snapshot(ta: dict[str, Any]) -> dict[str, Any]:
    return {
        "assessment_id": int(ta["id"]),
        "assessment_ref": f"threat_assessment#{ta['id']}",
        "version": assessment_version(ta),
        "评估对象": ta.get("评估对象", ""),
        "威胁类别": ta.get("威胁类别", ""),
        "威胁程度": ta.get("威胁程度", ""),
        "评估人": ta.get("评估人", ""),
        "评估日期": ta.get("评估日期", ""),
        "status": ta.get("status", ""),
    }


def public_assessment(ta: dict[str, Any]) -> dict[str, Any]:
    """返回给前端/调用方的评估摘要（含版本与更正批次）。"""
    return {
        "id": ta["id"],
        "status": ta.get("status"),
        "version": assessment_version(ta),
        "评估对象": ta.get("评估对象", ""),
        "威胁类别": ta.get("威胁类别", ""),
        "威胁程度": ta.get("威胁程度", ""),
        "评估人": ta.get("评估人", ""),
        "评估日期": ta.get("评估日期", ""),
        "corrections": ta.get("corrections", []),
        "events": ta.get("events", []),
    }


def resolve_assessment(material: dict[str, Any], explicit_id: Any = None) -> tuple[dict[str, Any] | None, str]:
    """解析资料实际采用的签发记录。

    优先使用显式指定（接口参数或资料上的「采用评估编号」，支持 `threat_assessment#9`
    这类引用串）；未指定时按宣教主题关键词匹配仍「已签发」的评估（兼容旧数据）。
    """
    raw = explicit_id if explicit_id not in (None, "") else material.get("采用评估编号")
    if raw not in (None, ""):
        match = re.search(r"\d+", str(raw))
        if not match:
            return None, f"采用评估编号「{raw}」无法识别为威胁评估记录"
        ta = store.find("threat_assessment", int(match.group(0)))
        if ta is None:
            return None, f"采用的威胁评估记录 threat_assessment#{match.group(0)} 不存在"
        return ta, ""

    theme = str(material.get("宣教主题", ""))
    kw = THEME_KEYWORDS.get(theme, theme)
    related = [
        t for t in store.rows("threat_assessment")
        if kw in str(t.get("威胁类别", "")) and t.get("status") == "已签发"
    ]
    if not related:
        return None, f"宣教主题「{theme}」暂无仍有效的已签发威胁评估记录支撑，请先签发评估并在资料上指定采用记录"
    return sorted(related, key=lambda t: int(t["id"]))[0], ""


def usable_receipt(material_id: int) -> dict[str, Any] | None:
    for receipt in store.rows("publish_receipts"):
        if receipt.get("material_id") == material_id and receipt.get("status") == "可用":
            return receipt
    return None


def accepted_column_delivery(manuscript_no: str, material_id: int) -> dict[str, Any] | None:
    """栏目台账中是否已经收下同一原稿（按原稿编号 + 资料 id 双重核对）。"""
    for delivery in store.rows("column_deliveries"):
        if not delivery.get("accepted"):
            continue
        if delivery.get("material_id") == material_id:
            return delivery
        if manuscript_no and str(delivery.get("manuscript_no") or delivery.get("seen_manuscript_no") or "") == manuscript_no:
            return delivery
    return None


def find_handover(hid: int) -> dict[str, Any] | None:
    return next((h for h in store.rows("publish_handovers") if int(h["id"]) == int(hid)), None)


def find_delivery(did: int) -> dict[str, Any] | None:
    return next((d for d in store.rows("column_deliveries") if int(d["id"]) == int(did)), None)


def find_order(oid: int) -> dict[str, Any] | None:
    return next((o for o in store.rows("publish_orders") if int(o["id"]) == int(oid)), None)


def latest_order(material_id: int) -> dict[str, Any] | None:
    orders = [o for o in store.rows("publish_orders") if o.get("material_id") == material_id]
    return orders[-1] if orders else None


def upsert_citation(
    ta: dict[str, Any],
    material: dict[str, Any],
    version: int,
    adopted_by: str,
    order_id: int | None,
    receipt_id: int | None = None,
) -> dict[str, Any]:
    """登记/更新「资料实际采用某签发版本」的引用台账。同资料同版本只保留一条。"""
    citations = store.rows("assessment_citations")
    for cite in citations:
        if (
            cite.get("assessment_id") == int(ta["id"])
            and cite.get("material_id") == int(material["id"])
            and int(cite.get("version") or 0) == int(version)
        ):
            cite.update({
                "manuscript_no": manuscript_no_of(material),
                "material_name": material.get("资料名称", ""),
                "adopted_by": adopted_by or cite.get("adopted_by", ""),
                "order_id": order_id if order_id is not None else cite.get("order_id"),
                "receipt_id": receipt_id if receipt_id is not None else cite.get("receipt_id"),
            })
            return cite
    cite = {
        "id": next_id(citations),
        "assessment_id": int(ta["id"]),
        "version": int(version),
        "material_id": int(material["id"]),
        "manuscript_no": manuscript_no_of(material),
        "material_name": material.get("资料名称", ""),
        "adopted_by": adopted_by,
        "adopted_at": now_str(),
        "order_id": order_id,
        "receipt_id": receipt_id,
        "review_state": "",
        "review_id": None,
        "reviewer": "",
        "review_note": "",
        "reviewed_at": "",
    }
    citations.append(cite)
    return cite


def _block_handover(
    handover: dict[str, Any],
    gate: str,
    reason: str,
    actor: str,
    extra: dict[str, Any] | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    attempt = {"at": now_str(), "actor": actor, "result": "blocked", "gate": gate, "reason": reason}
    handover.setdefault("attempts", []).append(attempt)
    handover["last_block"] = {"at": attempt["at"], "gate": gate, "reason": reason}
    add_event(handover.setdefault("events", []), actor, "发出被阻断", f"[{gate}] {reason}")
    data: dict[str, Any] = {"block": {"gate": gate, "reason": reason}, "handover": handover}
    if extra:
        data.update(extra)
    return False, reason, data


# ─────────────────────────── 核心流程（在事务内调用） ───────────────────────────

def submit_to_column_core(
    material_id: int,
    operator: str = "",
    basis_assessment_id: Any = None,
    note: str = "",
) -> tuple[bool, str, dict[str, Any] | None]:
    """甲（当前发布负责人）把正式稿送对外宣教栏，创建发布单与原稿编号。"""
    material = store.find("public_education", material_id)
    if material is None:
        return False, f"宣教资料 {material_id} 不存在", None

    receipt = usable_receipt(material_id)
    if receipt is not None:
        return False, (
            f"《{material.get('资料名称')}》已有可用回执 {receipt['receipt_no']}，"
            "同一稿件这次发布最多产生一份可用回执"
        ), {"receipt": receipt, "material": material}

    owner = str(material.get("publish_owner") or material.get("制作人") or "").strip()
    actor = (operator or owner).strip()

    # 交接生效后，原负责人甲不能再发起该稿的新发布。
    if material.get("handover_id") and material.get("publish_owner") and actor != str(material["publish_owner"]):
        return False, (
            f"交接单 {material.get('handover_no') or material.get('handover_id')} 已生效，"
            f"发布负责人已变更为「{material['publish_owner']}」，「{actor}」不能再发起新的发布"
        ), {"material": material}

    if not str(material.get("发布日期") or "").strip():
        return False, "请先填写发布日期后再送栏发布", {"material": material}

    ta, err = resolve_assessment(material, basis_assessment_id)
    if err:
        return False, err, {"material": material}
    assert ta is not None
    if ta.get("status") != "已签发":
        return False, (
            f"支撑评估 {ta['id']}（{ta.get('评估对象','')}）当前状态为「{ta.get('status')}」"
            f"（签发版本 v{assessment_version(ta)}），不是仍有效的已签发记录；"
            "支撑评估变为需更新后，尚未发布的稿件不得凭它送栏发布"
        ), {"material": material, "assessment": public_assessment(ta)}

    manuscript_no = manuscript_no_of(material)
    basis = basis_snapshot(ta)
    content = content_snapshot(material)

    orders = store.rows("publish_orders")
    order_id = next_id(orders)
    round_no = sum(1 for o in orders if o.get("material_id") == material_id) + 1
    order = {
        "id": order_id,
        "order_no": f"FB-{order_id:04d}",
        "material_id": material_id,
        "manuscript_no": manuscript_no,
        "material_name": material.get("资料名称", ""),
        "round": round_no,
        "source": "direct",
        "handover_id": None,
        "parent_order_id": None,
        "handler": actor or owner,
        "handler_role": "原发布负责人",
        "basis": basis,
        "content": content,
        "status": "已送栏待受理",
        "block_reason": "",
        "column_delivery_id": None,
        "receipt_id": None,
        "note": note,
        "created_at": now_str(),
        "updated_at": now_str(),
        "events": [
            {"at": now_str(), "actor": actor or owner, "action": "提交送栏",
             "detail": f"正式稿送{COLUMN_NAME}，原稿编号 {manuscript_no}，"
                       f"依据签发记录 {basis['assessment_ref']} v{basis['version']}"}
        ],
    }
    orders.append(order)
    upsert_citation(ta, material, basis["version"], order["handler"], order_id)

    material["原稿编号"] = manuscript_no
    material["采用评估编号"] = str(ta["id"])
    material["采用版本"] = basis["version"]
    material["publish_owner"] = owner or actor
    material["publish_state"] = "已送栏待反馈"
    material["status"] = "发布中"
    material["pending"] = True
    material["abnormal"] = False

    return True, (
        f"《{material.get('资料名称')}》正式稿已送{COLUMN_NAME}（原稿编号 {manuscript_no}，"
        f"依据 {basis['assessment_ref']} v{basis['version']}），等待栏目接收结果反馈"
    ), {"order": order, "material": material, "manuscript_no": manuscript_no, "basis": basis}


def direct_publish_core(
    material_id: int,
    operator: str = "",
    basis_assessment_id: Any = None,
) -> tuple[bool, str, dict[str, Any] | None]:
    """通用「发布资料」动作的同步路径：核验有效评估后直接发布并落可用回执。

    保留旧工作台的即时发布语义；回执同样记录办理人、依据版本与发布内容快照。
    """
    material = store.find("public_education", material_id)
    if material is None:
        return False, f"宣教资料 {material_id} 不存在", None
    receipt = usable_receipt(material_id)
    if receipt is not None:
        return True, f"该资料已发布，回执 {receipt['receipt_no']}", {"receipt": receipt, "material": material}

    if not str(material.get("发布日期") or "").strip():
        return False, "请先填写发布日期", {"material": material}
    ta, err = resolve_assessment(material, basis_assessment_id)
    if err:
        return False, err, {"material": material}
    assert ta is not None
    if ta.get("status") != "已签发":
        return False, (
            f"支撑评估 {ta['id']} 当前状态为「{ta.get('status')}」（v{assessment_version(ta)}），"
            "已不再是有效签发记录，不能凭以发布；请先取得重新签发的有效评估"
        ), {"material": material, "assessment": public_assessment(ta)}

    actor = (operator or str(material.get("publish_owner") or material.get("制作人") or "")).strip()
    manuscript_no = manuscript_no_of(material)
    basis = basis_snapshot(ta)
    content = content_snapshot(material)

    orders = store.rows("publish_orders")
    order_id = next_id(orders)
    order = {
        "id": order_id, "order_no": f"FB-{order_id:04d}", "material_id": material_id,
        "manuscript_no": manuscript_no, "material_name": material.get("资料名称", ""),
        "round": sum(1 for o in orders if o.get("material_id") == material_id) + 1,
        "source": "direct", "handover_id": None, "parent_order_id": None,
        "handler": actor, "handler_role": "发布负责人", "basis": basis, "content": content,
        "status": "已回执发布", "block_reason": "", "column_delivery_id": None, "receipt_id": None,
        "note": "工作台直接发布", "created_at": now_str(), "updated_at": now_str(),
        "events": [{"at": now_str(), "actor": actor, "action": "发布资料",
                    "detail": f"核验 {basis['assessment_ref']} v{basis['version']} 仍有效，直接发布"}],
    }
    orders.append(order)

    receipts = store.rows("publish_receipts")
    receipt_id = next_id(receipts)
    receipt = {
        "id": receipt_id, "receipt_no": f"HZ-{receipt_id:04d}", "receipt_kind": "发布回执",
        "status": "可用", "material_id": material_id, "manuscript_no": manuscript_no,
        "material_name": material.get("资料名称", ""), "order_id": order_id, "handover_id": None,
        "handler": actor, "handler_role": "发布负责人", "source": "direct",
        "channel": "工作台直接发布", "column_delivery_id": None, "column_delivery_no": "",
        "basis": basis, "content": content, "created_at": now_str(), "confirmed_at": now_str(),
        "message": "发布成功；回执保留办理人、依据签发版本与发布内容",
    }
    receipts.append(receipt)
    order["receipt_id"] = receipt_id
    upsert_citation(ta, material, basis["version"], actor, order_id, receipt_id)

    material["原稿编号"] = manuscript_no
    material["采用评估编号"] = str(ta["id"])
    material["采用版本"] = basis["version"]
    material["publish_owner"] = material.get("publish_owner") or actor
    material["publish_state"] = "已发布"
    material["status"] = "已发布"
    material["pending"] = False
    material["abnormal"] = False
    material["receipt_id"] = receipt_id
    material["发布办理人"] = actor

    return True, f"《{material.get('资料名称')}》已发布，回执 {receipt['receipt_no']}，实际办理人 {actor}", {
        "receipt": receipt, "order": order, "material": material,
    }


def create_handover_core(
    material_id: int,
    from_owner: str = "",
    to_owner: str = "",
    note: str = "",
    operator: str = "",
) -> tuple[bool, str, dict[str, Any] | None]:
    material = store.find("public_education", material_id)
    if material is None:
        return False, f"宣教资料 {material_id} 不存在", None

    if usable_receipt(material_id) is not None or material.get("status") == "已发布":
        return False, "该稿件已经发布并生成可用回执，无需再交接发布负责人", {"material": material}

    handovers = store.rows("publish_handovers")
    active = [h for h in handovers
              if h.get("material_id") == material_id and h.get("status") in ("已生效", "已接手")]
    if active:
        return False, f"该稿件已有生效中的交接单 {active[0]['handover_no']}，不能重复交接", {
            "handover": active[0], "material": material,
        }

    frm = str(from_owner or material.get("publish_owner") or material.get("制作人") or "").strip()
    to = str(to_owner or "").strip()
    if not frm:
        return False, "请指定原发布负责人（甲）", {"material": material}
    if not to:
        return False, "请指定接手发布负责人（乙）", {"material": material}
    if to == frm:
        return False, "接手负责人不能与原发布负责人为同一人", {"material": material}

    hid = next_id(handovers)
    manuscript_no = manuscript_no_of(material)
    handover = {
        "id": hid,
        "handover_no": f"JJ-{hid:04d}",
        "material_id": material_id,
        "manuscript_no": manuscript_no,
        "material_name": material.get("资料名称", ""),
        "from_owner": frm,
        "to_owner": to,
        "note": note,
        "status": "已生效",
        "created_at": now_str(),
        "effective_at": now_str(),
        "accepted_at": None,
        "completed_at": None,
        "receipt_id": None,
        "current_order_id": None,
        "last_block": None,
        "attempts": [],
        "events": [
            {"at": now_str(), "actor": operator or frm, "action": "发起宣教发布交接",
             "detail": f"原发布负责人「{frm}」将《{material.get('资料名称')}》（原稿 {manuscript_no}）"
                       f"的发布交接给「{to}」；交接即时生效，「{frm}」不能再发起该稿的新发布"}
        ],
    }
    handovers.append(handover)

    material["handover_id"] = hid
    material["handover_no"] = handover["handover_no"]
    material["previous_owner"] = frm
    material["publish_owner"] = to
    material["publish_state"] = "已交接"

    return True, (
        f"宣教发布交接单 {handover['handover_no']} 已生效：{frm} → {to}；"
        f"{to} 可在自己的工作台看到该稿件并凭有效签发评估继续发布、查看交接回执"
    ), {"handover": handover, "material": material}


def takeover_core(handover_id: int, operator: str = "") -> tuple[bool, str, dict[str, Any] | None]:
    handover = find_handover(handover_id)
    if handover is None:
        return False, f"交接单 {handover_id} 不存在", None
    if handover.get("status") == "已办结":
        return True, f"交接单 {handover['handover_no']} 已办结", {"handover": handover}
    if handover.get("status") == "已生效":
        handover["status"] = "已接手"
        handover["accepted_at"] = now_str()
        add_event(handover.setdefault("events", []), operator or handover["to_owner"], "确认接手",
                  f"接手负责人「{handover['to_owner']}」确认接手《{handover.get('material_name')}》发布")
    return True, f"「{handover['to_owner']}」已确认接手交接单 {handover['handover_no']}", {"handover": handover}


def send_via_handover_core(
    handover_id: int, operator: str = ""
) -> tuple[bool, str, dict[str, Any] | None]:
    """乙凭交接单尝试继续发出同稿；依次校验回执唯一性、评估有效性、栏目是否已收件。"""
    handover = find_handover(handover_id)
    if handover is None:
        return False, f"交接单 {handover_id} 不存在", None
    if handover.get("status") == "已办结":
        receipt = None
        if handover.get("receipt_id"):
            receipt = next((r for r in store.rows("publish_receipts") if r["id"] == handover["receipt_id"]), None)
        return False, f"交接单 {handover['handover_no']} 已办结并生成回执，不能重复发出", {
            "handover": handover, "receipt": receipt,
        }

    actor = str(operator or handover.get("to_owner") or "").strip()
    if operator and str(operator).strip() != str(handover.get("to_owner")):
        return _block_handover(
            handover, "owner_mismatch",
            f"交接单 {handover['handover_no']} 指定接手人为「{handover['to_owner']}」，「{operator}」无权使用该交接发出",
            operator,
        )

    material = store.find("public_education", int(handover["material_id"]))
    if material is None:
        return False, f"交接单关联的宣教资料 {handover['material_id']} 不存在", {"handover": handover}

    receipt = usable_receipt(material["id"])
    if receipt is not None:
        return _block_handover(
            handover, "receipt_exists",
            f"同一稿件本次发布已有可用回执 {receipt['receipt_no']}，最多产生一份可用回执",
            actor, {"receipt": receipt, "material": material},
        )

    # 闸门一：支撑评估必须仍是有效「已签发」版本。
    ta, err = resolve_assessment(material)
    if err:
        return _block_handover(handover, "assessment_invalid", err, actor, {"material": material})
    assert ta is not None
    if ta.get("status") != "已签发":
        reason = (
            f"支撑评估 {ta['id']}（{ta.get('评估对象','')} / {ta.get('威胁类别','')}）当前状态为"
            f"「{ta.get('status')}」，签发版本 v{assessment_version(ta)} 已不再有效；"
            "支撑评估变为需更新后，尚未发布的稿件不得凭它发布，请先取得重新签发的有效评估"
        )
        return _block_handover(handover, "assessment_needs_update", reason, actor, {
            "assessment": public_assessment(ta), "material": material,
        })

    manuscript_no = manuscript_no_of(material)

    # 闸门二：对外宣教栏是否已经收下甲的正式稿（按实际原稿编号核对栏目台账）。
    delivery = accepted_column_delivery(manuscript_no, material["id"])
    if delivery is not None:
        seen_no = delivery.get("seen_manuscript_no") or delivery.get("manuscript_no") or manuscript_no
        reason = (
            f"{COLUMN_NAME}已经收下原发布负责人「{delivery.get('sent_by') or handover.get('from_owner')}」"
            f"的正式稿（栏目交付单 {delivery['delivery_no']}，交付详情核对到的原稿编号为 {seen_no}），"
            "工作台尚未收到栏目接收结果反馈；同一稿件这次发布不能再次送出"
        )
        return _block_handover(handover, "column_already_accepted", reason, actor, {
            "column_delivery": delivery, "material": material,
        })

    # 两道闸门通过：乙用同一交接继续送出，形成乙名下的新发布单（保留与甲原单的续接关系）。
    basis = basis_snapshot(ta)
    content = content_snapshot(material)
    orders = store.rows("publish_orders")
    order_id = next_id(orders)
    parent = latest_order(material["id"])
    order = {
        "id": order_id,
        "order_no": f"FB-{order_id:04d}",
        "material_id": material["id"],
        "manuscript_no": manuscript_no,
        "material_name": material.get("资料名称", ""),
        "round": (max((o.get("round", 1) for o in orders if o.get("material_id") == material["id"]), default=0)) + 1,
        "source": "handover",
        "handover_id": handover["id"],
        "parent_order_id": parent["id"] if parent else None,
        "handler": handover["to_owner"],
        "handler_role": "交接接手发布负责人",
        "basis": basis,
        "content": content,
        "status": "已送栏待受理",
        "block_reason": "",
        "column_delivery_id": None,
        "receipt_id": None,
        "note": f"凭交接单 {handover['handover_no']} 继续送出",
        "created_at": now_str(),
        "updated_at": now_str(),
        "events": [
            {"at": now_str(), "actor": handover["to_owner"], "action": "交接发出",
             "detail": f"乙「{handover['to_owner']}」凭交接单 {handover['handover_no']} 继续送出同稿 "
                       f"{manuscript_no}，依据 {basis['assessment_ref']} v{basis['version']}"}
        ],
    }
    orders.append(order)
    upsert_citation(ta, material, basis["version"], handover["to_owner"], order_id)

    handover["status"] = "已接手"
    if not handover.get("accepted_at"):
        handover["accepted_at"] = now_str()
    handover["current_order_id"] = order_id
    handover.setdefault("attempts", []).append(
        {"at": now_str(), "actor": actor, "result": "sent", "order_id": order_id})
    add_event(handover.setdefault("events", []), handover["to_owner"], "凭交接发出",
              f"发布单 {order['order_no']} 已送{COLUMN_NAME}，等待栏目反馈；回执将记录实际办理人 {handover['to_owner']}")

    material["原稿编号"] = manuscript_no
    material["采用评估编号"] = str(ta["id"])
    material["采用版本"] = basis["version"]
    material["publish_owner"] = handover["to_owner"]
    material["publish_state"] = "交接送出待反馈"
    material["status"] = "发布中"
    material["pending"] = True
    material["abnormal"] = False

    return True, (
        f"「{handover['to_owner']}」已凭交接单 {handover['handover_no']} 继续送出《{material.get('资料名称')}》"
        f"（原稿编号 {manuscript_no}，发布单 {order['order_no']}，依据 {basis['assessment_ref']} v{basis['version']}）；"
        f"栏目反馈后，交接回执会标明实际发布办理人为「{handover['to_owner']}」"
    ), {"order": order, "handover": handover, "material": material, "basis": basis}


def column_intake_core(payload: dict[str, Any]) -> tuple[bool, str, dict[str, Any] | None]:
    """模拟对外宣教栏收件：登记栏目实际看到的原稿编号与受理结果（可不反馈工作台）。"""
    material = None
    material_id = payload.get("material_id")
    if material_id:
        material = store.find("public_education", int(material_id))
    manuscript_no = str(payload.get("manuscript_no") or "").strip()
    if material is None and manuscript_no:
        material = next((m for m in store.rows("public_education")
                         if str(m.get("原稿编号") or "") == manuscript_no), None)
    if material is None and payload.get("order_id"):
        order = find_order(int(payload["order_id"]))
        if order:
            material = store.find("public_education", int(order["material_id"]))
    if material is None:
        return False, "无法定位宣教资料：请提供 material_id、原稿编号或 order_id", None

    manuscript_no = manuscript_no_of(material)
    order = None
    if payload.get("order_id"):
        order = find_order(int(payload["order_id"]))
    if order is None:
        order = latest_order(material["id"])

    accepted_flag = bool(payload.get("accepted", True))
    result = str(payload.get("accept_status") or payload.get("result") or "").strip()
    if result in ("已退回", "rejected", "退回"):
        accept_status, accepted_flag = "已退回", False
    elif result in ("未收下", "not_accepted") or not accepted_flag:
        accept_status, accepted_flag = "未收下", False
    else:
        accept_status, accepted_flag = "已收下", True

    deliveries = store.rows("column_deliveries")
    did = next_id(deliveries)
    seen_no = str(payload.get("seen_manuscript_no") or manuscript_no).strip() or manuscript_no
    delivery = {
        "id": did,
        "delivery_no": f"LM-{did:04d}",
        "channel": COLUMN_NAME,
        "material_id": material["id"],
        "manuscript_no": manuscript_no,
        "seen_manuscript_no": seen_no,
        "material_name": material.get("资料名称", ""),
        "order_id": order["id"] if order else None,
        "receipt_id": None,
        "content_snapshot": content_snapshot(material),
        "sent_by": (order.get("handler") if order else
                    material.get("publish_owner") or material.get("制作人") or ""),
        "editor": str(payload.get("editor") or f"{COLUMN_NAME}值班编辑"),
        "accepted": accepted_flag,
        "accept_status": accept_status,
        "accepted_at": now_str(),
        "feedback_status": "未反馈",
        "feedback_at": None,
        "column_publisher": "",
        "published_at": None,
        "receipt_no": "",
        "note": str(payload.get("note") or ""),
        "events": [
            {"at": now_str(), "actor": COLUMN_NAME, "action": "收件登记",
             "detail": f"栏目交付单 LM-{did:04d} 实际核对原稿编号 {seen_no}；受理结果：{accept_status}；"
                       "接收结果暂不反馈工作台"}
        ],
    }
    deliveries.append(delivery)

    if order is not None:
        order["column_delivery_id"] = did
        order["updated_at"] = now_str()
        if accepted_flag:
            order["status"] = "栏目已收下待反馈"
            add_event(order.setdefault("events", []), COLUMN_NAME, "收下原稿",
                      f"交付单 {delivery['delivery_no']} 已收下原稿 {manuscript_no}，等待向工作台反馈")
            material["publish_state"] = "栏目已收下待反馈"
        else:
            order["status"] = "栏目未受理"
            order["block_reason"] = f"{COLUMN_NAME}未收下正式稿（{accept_status}）：{delivery['note'] or '栏目未受理该稿'}"
            add_event(order.setdefault("events", []), COLUMN_NAME, "未收下原稿",
                      f"交付单 {delivery['delivery_no']} 结果为{accept_status}，原发布单 {order['order_no']} 未办结")
            material["publish_state"] = "栏目未受理"

    return True, (
        f"{COLUMN_NAME}已登记交付单 {delivery['delivery_no']}：实际看到原稿编号 {seen_no}，"
        f"受理结果「{accept_status}」，当前未向工作台反馈"
    ), {"delivery": delivery, "material": material, "order": order}


def column_feedback_core(delivery_id: int, payload: dict[str, Any]) -> tuple[bool, str, dict[str, Any] | None]:
    """栏目把接收/发布结果反馈工作台：成功时生成唯一可用回执并办结发布单/交接。"""
    delivery = find_delivery(delivery_id)
    if delivery is None:
        return False, f"栏目交付单 {delivery_id} 不存在", None

    if delivery.get("feedback_status") == "已反馈":
        existing = None
        if delivery.get("receipt_no"):
            existing = next((r for r in store.rows("publish_receipts")
                             if r.get("receipt_no") == delivery["receipt_no"]), None)
        if existing is None:
            existing = usable_receipt(delivery.get("material_id", -1))
        return True, f"交付单 {delivery['delivery_no']} 已反馈过，回执 {existing['receipt_no'] if existing else ''} 仍有效", {
            "delivery": delivery, "receipt": existing,
        }

    result = str(payload.get("result") or "published").strip()
    order = find_order(int(delivery["order_id"])) if delivery.get("order_id") else None
    if order is None:
        order = latest_order(int(delivery["material_id"]))
    material = store.find("public_education", int(delivery["material_id"]))
    if material is None:
        return False, f"交付单关联资料 {delivery['material_id']} 不存在", {"delivery": delivery}

    if result in ("rejected", "退回"):
        delivery["feedback_status"] = "已反馈"
        delivery["feedback_at"] = now_str()
        delivery["accept_status"] = "已退回"
        delivery["accepted"] = False
        add_event(delivery.setdefault("events", []), COLUMN_NAME, "反馈退回",
                  f"栏目反馈稿件被退回：{payload.get('note') or ''}")
        if order is not None:
            order["status"] = "栏目退回"
            order["block_reason"] = f"栏目退回：{payload.get('note') or '不符合栏目发布要求'}"
            add_event(order.setdefault("events", []), COLUMN_NAME, "反馈退回", order["block_reason"])
        material["publish_state"] = "栏目退回"
        return True, f"{COLUMN_NAME}已反馈退回，未生成发布回执", {"delivery": delivery, "order": order, "material": material}

    # 成功发布：同一稿件最多一份可用回执（幂等保护）。
    receipt = usable_receipt(material["id"])
    if receipt is not None:
        delivery["feedback_status"] = "已反馈"
        delivery["feedback_at"] = now_str()
        delivery["receipt_no"] = receipt["receipt_no"]
        delivery["receipt_id"] = receipt["id"]
        delivery["column_publisher"] = payload.get("column_publisher") or receipt.get("handler") or ""
        return True, f"该稿件已存在可用回执 {receipt['receipt_no']}，不重复生成", {
            "receipt": receipt, "delivery": delivery, "material": material,
        }

    assert order is not None, "栏目反馈发布时必须有关联发布单"

    # 回执出具前再次核验依据评估仍为有效签发（评估可能在送栏后变为需更新）。
    basis_aid = int((order.get("basis") or {}).get("assessment_id") or 0)
    current_ta = store.find("threat_assessment", basis_aid) if basis_aid else None
    if current_ta is None or current_ta.get("status") != "已签发":
        cur_status = current_ta.get("status") if current_ta else "记录不存在"
        return False, (
            f"栏目反馈发布时核验依据：签发记录 threat_assessment#{basis_aid} 当前状态为「{cur_status}」，"
            "支撑评估已失效，尚未发布的稿件不得生成发布回执；请取得重新签发的有效评估后再处理"
        ), {"delivery": delivery, "order": order, "material": material,
            "assessment": public_assessment(current_ta) if current_ta else None}

    receipts = store.rows("publish_receipts")
    receipt_id = next_id(receipts)
    handler = order.get("handler") or delivery.get("sent_by") or material.get("制作人") or ""
    receipt = {
        "id": receipt_id,
        "receipt_no": f"HZ-{receipt_id:04d}",
        "receipt_kind": "交接发布回执" if order.get("source") == "handover" else "发布回执",
        "status": "可用",
        "material_id": material["id"],
        "manuscript_no": order.get("manuscript_no") or delivery.get("manuscript_no") or manuscript_no_of(material),
        "material_name": material.get("资料名称", ""),
        "order_id": order["id"],
        "handover_id": order.get("handover_id"),
        "handler": handler,
        "handler_role": order.get("handler_role", "发布负责人"),
        "source": order.get("source", "direct"),
        "channel": COLUMN_NAME,
        "column_delivery_id": delivery["id"],
        "column_delivery_no": delivery["delivery_no"],
        "basis": order.get("basis") or basis_snapshot(resolve_assessment(material)[0] or {}),
        "content": order.get("content") or content_snapshot(material),
        "created_at": now_str(),
        "confirmed_at": now_str(),
        "message": (
            f"{COLUMN_NAME}反馈发布成功；本回执为同一稿件本次发布唯一可用回执，"
            f"永久保留实际办理人「{handler}」、依据签发记录 "
            f"{(order.get('basis') or {}).get('assessment_ref', '')} v{(order.get('basis') or {}).get('version', '')} "
            "与发布内容快照"
        ),
    }
    receipts.append(receipt)

    order["status"] = "已回执发布"
    order["receipt_id"] = receipt_id
    order["updated_at"] = now_str()
    add_event(order.setdefault("events", []), COLUMN_NAME, "回执发布",
              f"栏目反馈发布成功，可用回执 {receipt['receipt_no']}，实际办理人：{handler}")

    delivery["feedback_status"] = "已反馈"
    delivery["feedback_at"] = now_str()
    delivery["column_publisher"] = str(payload.get("column_publisher") or handler)
    delivery["published_at"] = now_str()
    delivery["receipt_no"] = receipt["receipt_no"]
    delivery["receipt_id"] = receipt_id
    add_event(delivery.setdefault("events", []), COLUMN_NAME, "反馈发布",
              f"已向工作台反馈发布结果，回执 {receipt['receipt_no']}，栏目侧实际发布人：{delivery['column_publisher']}")

    material["status"] = "已发布"
    material["pending"] = False
    material["abnormal"] = False
    material["publish_state"] = "已发布"
    material["receipt_id"] = receipt_id
    material["发布办理人"] = handler
    if not str(material.get("发布日期") or "").strip():
        material["发布日期"] = today_str()

    for cite in store.rows("assessment_citations"):
        if cite.get("material_id") == material["id"] and int(cite.get("version") or 0) == int(
            receipt["basis"].get("version") or 0
        ):
            cite["receipt_id"] = receipt_id

    handover = None
    if order.get("handover_id"):
        handover = find_handover(int(order["handover_id"]))
        if handover is not None:
            handover["status"] = "已办结"
            handover["completed_at"] = now_str()
            handover["receipt_id"] = receipt_id
            add_event(handover.setdefault("events", []), handler, "交接发布办结",
                      f"交接链路发布完成，回执 {receipt['receipt_no']}，实际办理人「{handler}」")

    return True, (
        f"{COLUMN_NAME}反馈发布成功，生成发布交接回执 {receipt['receipt_no']}："
        f"实际发布办理人「{handler}」；栏目交付单 {delivery['delivery_no']} 记录的原稿编号 "
        f"{delivery.get('seen_manuscript_no') or delivery.get('manuscript_no')} 与工作台一致"
    ), {"receipt": receipt, "delivery": delivery, "order": order, "material": material, "handover": handover}


def register_review_core(
    assessment_id: int,
    material_id: int,
    conclusion: str,
    reviewer: str = "",
    note: str = "",
) -> tuple[bool, str, dict[str, Any] | None]:
    """评估员从威胁评估页核对实际引用，关联资料并登记需复核/可维持结论。"""
    ta = store.find("threat_assessment", assessment_id)
    if ta is None:
        return False, f"威胁评估记录 {assessment_id} 不存在", None
    if conclusion not in REVIEW_CONCLUSIONS:
        return False, f"复核结论只能是「{'、'.join(REVIEW_CONCLUSIONS)}」", None
    material = store.find("public_education", material_id)
    if material is None:
        return False, f"宣教资料 {material_id} 不存在", None

    citations = store.rows("assessment_citations")
    candidates = [c for c in citations
                  if c.get("assessment_id") == int(assessment_id) and c.get("material_id") == int(material_id)]
    cite = candidates[-1] if candidates else None
    if cite is None:
        # 评估员在威胁评估页主动关联这份资料：按资料当前采用版本补登引用。
        resolved, err = resolve_assessment(material, assessment_id)
        version = assessment_version(ta)
        if resolved is not None and int(resolved["id"]) != int(assessment_id):
            return False, f"资料《{material.get('资料名称')}》实际采用的是 {resolved['id']}，不是本签发记录", {
                "material": material,
            }
        cite = {
            "id": next_id(citations),
            "assessment_id": int(assessment_id),
            "version": version,
            "material_id": int(material_id),
            "manuscript_no": manuscript_no_of(material),
            "material_name": material.get("资料名称", ""),
            "adopted_by": material.get("publish_owner") or material.get("制作人") or "",
            "adopted_at": now_str(),
            "order_id": latest_order(material_id)["id"] if latest_order(material_id) else None,
            "receipt_id": material.get("receipt_id"),
            "review_state": "", "review_id": None, "reviewer": "", "review_note": "", "reviewed_at": "",
        }
        citations.append(cite)

    reviews = store.rows("assessment_reviews")
    review_id = next_id(reviews)
    who = reviewer or str(ta.get("评估人") or "评估员")
    review = {
        "id": review_id,
        "review_no": f"FH-{review_id:04d}",
        "assessment_id": int(assessment_id),
        "assessment_version": int(cite.get("version") or 0),
        "material_id": int(material_id),
        "manuscript_no": cite.get("manuscript_no") or manuscript_no_of(material),
        "material_name": material.get("资料名称", ""),
        "conclusion": conclusion,
        "reviewer": who,
        "note": note,
        "trigger": "manual",
        "created_at": now_str(),
    }
    reviews.append(review)

    cite["review_state"] = conclusion
    cite["review_id"] = review_id
    cite["reviewer"] = who
    cite["review_note"] = note
    cite["reviewed_at"] = now_str()
    material["复核状态"] = conclusion
    if conclusion == "需复核":
        material["abnormal"] = True

    add_event(ta.setdefault("events", []), who, "登记复核结论",
              f"对资料《{material.get('资料名称')}》（{cite.get('manuscript_no')}，采用 v{cite.get('version')}）"
              f"登记结论：{conclusion}。{note}")

    return True, (
        f"已在威胁评估 {assessment_id}（v{cite.get('version')}）下关联《{material.get('资料名称')}》"
        f"并登记结论「{conclusion}」（评估员：{who}）"
    ), {"review": review, "citation": cite, "material": material, "assessment": public_assessment(ta)}


def accept_correction_core(
    assessment_id: int, operator: str = "", note: str = ""
) -> tuple[bool, str, dict[str, Any] | None]:
    """评估受理更正：只把采用该签发版本的资料纳入复核，其他报告的引用不动。"""
    ta = store.find("threat_assessment", assessment_id)
    if ta is None:
        return False, f"威胁评估记录 {assessment_id} 不存在", None

    version = assessment_version(ta)
    corrections = ta.setdefault("corrections", [])
    batch_no = f"GZ-T{assessment_id}-{len(corrections) + 1}"
    actor = operator or str(ta.get("评估人") or "评估员")
    correction = {
        "batch_no": batch_no, "at": now_str(), "actor": actor,
        "version": version,
        "note": note or f"受理 threat_assessment#{assessment_id} v{version} 更正，启动引用资料复核",
    }
    corrections.append(correction)
    add_event(ta.setdefault("events", []), actor, "受理更正",
              f"{batch_no}：受理 {ta.get('评估对象','')} 签发记录 v{version} 更正；"
              "仅把采用该版的资料纳入复核")

    ta["status"] = "评估中"
    ta["pending"] = True

    reviews = store.rows("assessment_reviews")
    swept: list[dict[str, Any]] = []
    for cite in store.rows("assessment_citations"):
        if int(cite.get("assessment_id") or 0) != int(assessment_id):
            continue
        if int(cite.get("version") or 0) != int(version):
            continue
        if cite.get("review_state") in REVIEW_CONCLUSIONS:
            continue  # 已有明确结论的不重复纳入
        cite["review_state"] = "待复核"
        review_id = next_id(reviews)
        task = {
            "id": review_id,
            "review_no": f"FH-{review_id:04d}",
            "assessment_id": int(assessment_id),
            "assessment_version": int(version),
            "material_id": int(cite["material_id"]),
            "manuscript_no": cite.get("manuscript_no", ""),
            "material_name": cite.get("material_name", ""),
            "conclusion": "待复核",
            "reviewer": actor,
            "note": f"评估更正 {batch_no} 自动纳入复核",
            "trigger": "correction_sweep",
            "batch_no": batch_no,
            "created_at": now_str(),
        }
        reviews.append(task)
        cite["review_id"] = review_id
        material = store.find("public_education", int(cite["material_id"]))
        if material is not None:
            material["复核状态"] = "待复核"
        swept.append({
            "material_id": int(cite["material_id"]),
            "manuscript_no": cite.get("manuscript_no", ""),
            "material_name": cite.get("material_name", ""),
            "version": int(version),
            "citation_id": cite.get("id"),
            "review_id": review_id,
        })

    return True, (
        f"已受理更正 {batch_no}（threat_assessment#{assessment_id} v{version}）："
        f"{len(swept)} 份采用该版的资料纳入复核；同主题但采用其他报告的资料维持原状态"
    ), {"correction": correction, "swept": swept, "assessment": public_assessment(ta)}


# ─────────────────────────── 供路由调用的服务门面 ───────────────────────────

class EducationFlowService:
    """路由层门面：每个写操作开一个多集合事务，核心函数在事务内完成。"""

    def board(self, role: str = "") -> dict[str, Any]:
        handovers = list(store.rows("publish_handovers"))
        materials = list(store.rows("public_education"))
        material_by_id = {int(m["id"]): m for m in materials}
        receipts = list(store.rows("publish_receipts"))
        receipt_by_id = {int(r["id"]): r for r in receipts}
        orders = list(store.rows("publish_orders"))
        latest_order_by_material: dict[int, dict[str, Any]] = {}
        for order in orders:
            latest_order_by_material[int(order["material_id"])] = order

        handover_views = []
        for h in sorted(handovers, key=lambda x: int(x["id"]), reverse=True):
            material = material_by_id.get(int(h["material_id"]))
            receipt = receipt_by_id.get(int(h["receipt_id"])) if h.get("receipt_id") else usable_receipt(int(h["material_id"]))
            handover_views.append({
                **h,
                "material": {
                    "id": material["id"],
                    "资料名称": material.get("资料名称", ""),
                    "宣教主题": material.get("宣教主题", ""),
                    "目标受众": material.get("目标受众", ""),
                    "status": material.get("status", ""),
                    "原稿编号": material.get("原稿编号", ""),
                    "publish_owner": material.get("publish_owner", ""),
                    "复核状态": material.get("复核状态", ""),
                } if material else None,
                "latest_order": latest_order_by_material.get(int(h["material_id"])),
                "receipt": receipt,
            })

        incoming = [h for h in handover_views if role and h.get("to_owner") == role]
        return {
            "role": role,
            "handovers": handover_views,
            "incoming": incoming,
            "orders": sorted(orders, key=lambda o: int(o["id"]), reverse=True),
            "receipts": sorted(receipts, key=lambda r: int(r["id"]), reverse=True),
            "column_deliveries": sorted(store.rows("column_deliveries"), key=lambda d: int(d["id"]), reverse=True),
            "materials": materials,
            "assessments": list(store.rows("threat_assessment")),
            "citations": list(store.rows("assessment_citations")),
            "reviews": sorted(store.rows("assessment_reviews"), key=lambda r: int(r["id"]), reverse=True),
        }

    def handover_detail(self, handover_id: int) -> dict[str, Any] | None:
        handover = find_handover(handover_id)
        if handover is None:
            return None
        return self.track(int(handover["material_id"]), handover_id=handover_id)

    def track(self, material_id: int, handover_id: int | None = None) -> dict[str, Any] | None:
        material = store.find("public_education", material_id)
        if material is None:
            return None
        mid = int(material_id)
        return {
            "material": material,
            "manuscript_no": material.get("原稿编号", ""),
            "orders": [o for o in store.rows("publish_orders") if o.get("material_id") == mid],
            "handovers": [h for h in store.rows("publish_handovers") if h.get("material_id") == mid],
            "column_deliveries": [d for d in store.rows("column_deliveries") if d.get("material_id") == mid],
            "receipts": [r for r in store.rows("publish_receipts") if r.get("material_id") == mid],
            "citations": [c for c in store.rows("assessment_citations") if c.get("material_id") == mid],
            "reviews": [r for r in store.rows("assessment_reviews") if r.get("material_id") == mid],
            "handover": find_handover(handover_id) if handover_id else None,
        }

    def list_deliveries(self) -> list[dict[str, Any]]:
        return sorted(store.rows("column_deliveries"), key=lambda d: int(d["id"]), reverse=True)

    def delivery_detail(self, delivery_id: int) -> dict[str, Any] | None:
        return find_delivery(delivery_id)

    def adoptions(self, assessment_id: int) -> dict[str, Any] | None:
        ta = store.find("threat_assessment", assessment_id)
        if ta is None:
            return None
        aid = int(assessment_id)
        citations = [c for c in store.rows("assessment_citations") if c.get("assessment_id") == aid]
        material_by_id = {int(m["id"]): m for m in store.rows("public_education")}
        reviews = [r for r in store.rows("assessment_reviews") if r.get("assessment_id") == aid]
        adoption_views = []
        for c in sorted(citations, key=lambda c: (int(c.get("version") or 0), int(c["id"]))):
            material = material_by_id.get(int(c["material_id"]))
            adoption_views.append({
                **c,
                "material": {
                    "id": material["id"],
                    "资料名称": material.get("资料名称", ""),
                    "宣教主题": material.get("宣教主题", ""),
                    "目标受众": material.get("目标受众", ""),
                    "status": material.get("status", ""),
                    "publish_owner": material.get("publish_owner", ""),
                    "制作人": material.get("制作人", ""),
                    "复核状态": material.get("复核状态", ""),
                    "发布办理人": material.get("发布办理人", ""),
                } if material else None,
                "reviews": [r for r in reviews if r.get("material_id") == int(c["material_id"])],
            })
        return {
            "assessment": public_assessment(ta),
            "assessment_row": ta,
            "adoptions": adoption_views,
            "reviews": sorted(reviews, key=lambda r: int(r["id"]), reverse=True),
        }

    # ── 写操作（各自开多集合事务） ──
    def submit(self, material_id: int, operator: str = "", basis_assessment_id: Any = None, note: str = ""):
        with store.work(*FLOW_MODULES):
            return submit_to_column_core(material_id, operator, basis_assessment_id, note)

    def direct_publish(self, material_id: int, operator: str = "", basis_assessment_id: Any = None):
        with store.work(*FLOW_MODULES):
            return direct_publish_core(material_id, operator, basis_assessment_id)

    def create_handover(self, material_id: int, from_owner: str, to_owner: str, note: str = "", operator: str = ""):
        with store.work(*FLOW_MODULES):
            return create_handover_core(material_id, from_owner, to_owner, note, operator)

    def takeover(self, handover_id: int, operator: str = ""):
        with store.work(*FLOW_MODULES):
            return takeover_core(handover_id, operator)

    def send(self, handover_id: int, operator: str = ""):
        with store.work(*FLOW_MODULES):
            return send_via_handover_core(handover_id, operator)

    def column_intake(self, payload: dict[str, Any]):
        with store.work(*FLOW_MODULES):
            return column_intake_core(payload)

    def column_feedback(self, delivery_id: int, payload: dict[str, Any]):
        with store.work(*FLOW_MODULES):
            return column_feedback_core(delivery_id, payload)

    def register_review(self, assessment_id: int, material_id: int, conclusion: str, reviewer: str = "", note: str = ""):
        with store.work(*FLOW_MODULES):
            return register_review_core(assessment_id, material_id, conclusion, reviewer, note)

    def accept_correction(self, assessment_id: int, operator: str = "", note: str = ""):
        with store.work(*FLOW_MODULES):
            return accept_correction_core(assessment_id, operator, note)


flow_service = EducationFlowService()
