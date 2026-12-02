"""宣教发布交接接口：交接台、送栏、对外宣教栏交付/反馈、评估引用与复核。

路由在资源路由之前注册，使用 /api/education 前缀；威胁评估引用/复核同时在
/api/threat_assessment/{id}/... 下提供别名，方便从威胁评估页直接调用。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.education_flow import flow_service

router = APIRouter(prefix="/api/education", tags=["宣教发布交接"])
threat_router = APIRouter(prefix="/api/threat_assessment", tags=["威胁评估引用复核"])


class HandoverCreateBody(BaseModel):
    material_id: int
    from_owner: str = ""
    to_owner: str
    note: str = ""
    operator: str = ""


class HandoverActorBody(BaseModel):
    operator: str = ""


class SubmitBody(BaseModel):
    operator: str = ""
    basis_assessment_id: int | str | None = None
    note: str = ""


class IntakeBody(BaseModel):
    material_id: int | None = None
    manuscript_no: str = ""
    order_id: int | None = None
    accepted: bool = True
    accept_status: str = ""
    result: str = ""
    editor: str = ""
    note: str = ""
    seen_manuscript_no: str = ""


class FeedbackBody(BaseModel):
    result: str = "published"
    column_publisher: str = ""
    note: str = ""
    operator: str = ""


class ReviewBody(BaseModel):
    material_id: int
    conclusion: str
    reviewer: str = ""
    note: str = ""


class CorrectionBody(BaseModel):
    operator: str = ""
    note: str = ""


def _result(ok: bool, message: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"ok": ok, "message": message}
    if data:
        payload.update(data)
    return payload


# ─────────────────────────── 交接台总览与查询 ───────────────────────────

@router.get("/board")
def board(role: str = "") -> dict[str, Any]:
    """交接工作台数据：交接单（含可接手队列）、发布单、回执、栏目交付、资料与评估。"""
    return flow_service.board(role)


@router.get("/handovers")
def list_handovers(role: str = "", owner: str = "", material_id: int | None = None) -> dict[str, Any]:
    data = flow_service.board(role or owner)
    handovers = data["handovers"]
    if owner and not role:
        handovers = [h for h in handovers if h.get("from_owner") == owner or h.get("to_owner") == owner]
    if material_id is not None:
        handovers = [h for h in handovers if h.get("material_id") == material_id]
    return {"items": handovers, "total": len(handovers)}


@router.post("/handovers")
def create_handover(body: HandoverCreateBody) -> dict[str, Any]:
    ok, message, data = flow_service.create_handover(
        body.material_id, body.from_owner, body.to_owner, body.note, body.operator)
    return _result(ok, message, data)


@router.get("/handovers/{handover_id}")
def handover_detail(handover_id: int) -> dict[str, Any]:
    detail = flow_service.handover_detail(handover_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"交接单 {handover_id} 不存在")
    return detail


@router.post("/handovers/{handover_id}/takeover")
def takeover_handover(handover_id: int, body: HandoverActorBody) -> dict[str, Any]:
    ok, message, data = flow_service.takeover(handover_id, body.operator)
    return _result(ok, message, data)


@router.post("/handovers/{handover_id}/send")
def send_via_handover(handover_id: int, body: HandoverActorBody) -> dict[str, Any]:
    """乙凭交接单尝试发出同稿；业务阻断（评估失效/栏目已收件）返回 ok=false 与结构化原因。"""
    ok, message, data = flow_service.send(handover_id, body.operator)
    return _result(ok, message, data)


# ─────────────────────────── 资料发布追踪 ───────────────────────────

@router.post("/materials/{material_id}/submit")
def submit_material(material_id: int, body: SubmitBody) -> dict[str, Any]:
    ok, message, data = flow_service.submit(
        material_id, body.operator, body.basis_assessment_id, body.note)
    return _result(ok, message, data)


@router.post("/materials/{material_id}/direct-publish")
def direct_publish_material(material_id: int, body: SubmitBody) -> dict[str, Any]:
    ok, message, data = flow_service.direct_publish(
        material_id, body.operator, body.basis_assessment_id)
    return _result(ok, message, data)


@router.get("/materials/{material_id}/track")
def material_track(material_id: int) -> dict[str, Any]:
    detail = flow_service.track(material_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"宣教资料 {material_id} 不存在")
    return detail


# ─────────────────────────── 对外宣教栏通道（外部系统模拟） ───────────────────────────

@router.get("/column/deliveries")
def list_column_deliveries() -> dict[str, Any]:
    items = flow_service.list_deliveries()
    return {"items": items, "total": len(items)}


@router.get("/column/deliveries/{delivery_id}")
def column_delivery_detail(delivery_id: int) -> dict[str, Any]:
    delivery = flow_service.delivery_detail(delivery_id)
    if delivery is None:
        raise HTTPException(status_code=404, detail=f"栏目交付单 {delivery_id} 不存在")
    return delivery


@router.post("/column/intake")
def column_intake(body: IntakeBody) -> dict[str, Any]:
    """对外宣教栏收件登记：记录栏目实际看到的原稿编号与受理结果，默认不反馈工作台。"""
    ok, message, data = flow_service.column_intake(body.model_dump())
    return _result(ok, message, data)


@router.post("/column/deliveries/{delivery_id}/feedback")
def column_feedback(delivery_id: int, body: FeedbackBody) -> dict[str, Any]:
    """栏目把接收/发布结果反馈工作台；成功时生成唯一可用回执。"""
    ok, message, data = flow_service.column_feedback(delivery_id, body.model_dump())
    return _result(ok, message, data)


# ─────────────────────────── 威胁评估引用核对与复核 ───────────────────────────

@router.get("/threats/{assessment_id}/adoptions")
def education_threat_adoptions(assessment_id: int) -> dict[str, Any]:
    data = flow_service.adoptions(assessment_id)
    if data is None:
        raise HTTPException(status_code=404, detail=f"威胁评估 {assessment_id} 不存在")
    return data


@router.post("/threats/{assessment_id}/reviews")
def education_register_review(assessment_id: int, body: ReviewBody) -> dict[str, Any]:
    ok, message, data = flow_service.register_review(
        assessment_id, body.material_id, body.conclusion, body.reviewer, body.note)
    return _result(ok, message, data)


@router.post("/threats/{assessment_id}/correction")
def education_accept_correction(assessment_id: int, body: CorrectionBody) -> dict[str, Any]:
    ok, message, data = flow_service.accept_correction(assessment_id, body.operator, body.note)
    return _result(ok, message, data)


# 威胁评估页自然路径别名：/api/threat_assessment/{id}/adoptions|reviews|correction
@threat_router.get("/{assessment_id}/adoptions")
def threat_adoptions(assessment_id: int) -> dict[str, Any]:
    return education_threat_adoptions(assessment_id)


@threat_router.post("/{assessment_id}/reviews")
def threat_register_review(assessment_id: int, body: ReviewBody) -> dict[str, Any]:
    return education_register_review(assessment_id, body)


@threat_router.post("/{assessment_id}/correction")
def threat_accept_correction(assessment_id: int, body: CorrectionBody) -> dict[str, Any]:
    return education_accept_correction(assessment_id, body)
