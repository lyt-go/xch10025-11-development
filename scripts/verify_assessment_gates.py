#!/usr/bin/env python3
"""补充核验：评估失效闸门在 送栏提交 与 栏目反馈出回执 两个关口同样生效。"""
import json
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8000"
PASS = FAIL = 0


def call(method, path, body=None):
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        print(f"  ❌ {name} -- {detail}")


def make_ta(name):
    _, d = call("POST", "/api/threat_assessment", {"values": {
        "评估对象": name, "威胁类别": "人兽冲突", "威胁程度": "中",
        "缓解建议": "巡护+补偿", "评估人": "李雪茹", "评估日期": "2026-12-01"}})
    tid = d["entry"]["id"]
    call("POST", f"/api/threat_assessment/{tid}/actions", {"action": "开始评估", "operator": "李雪茹"})
    _, d = call("POST", f"/api/threat_assessment/{tid}/actions", {"action": "签发报告", "operator": "李雪茹"})
    assert d["entry"]["version"] == 1
    return tid


def make_mat(name, tid):
    _, d = call("POST", "/api/public_education", {"values": {
        "资料名称": name, "宣教主题": "人兽冲突缓解", "目标受众": "公众",
        "资料形式": "图文", "发布日期": "2026-12-02", "制作人": "张凤龙",
        "采用评估编号": str(tid)}})
    return d["entry"]["id"]


# A. 评估已需更新时，甲的送栏提交被拦截
t3 = make_ta("闸门A评估")
call("POST", f"/api/threat_assessment/{t3}/actions", {"action": "申请更新", "operator": "李雪茹"})
m5 = make_mat("【闸门A】失效评估稿件", t3)
s, d = call("POST", f"/api/education/materials/{m5}/submit", {"operator": "张凤龙", "basis_assessment_id": t3})
check("需更新评估下专用送栏接口被拦截", d.get("ok") is False and "需更新" in d.get("message", ""), json.dumps(d, ensure_ascii=False)[:300])
s, d = call("POST", f"/api/public_education/{m5}/actions", {"action": "提交送栏", "operator": "张凤龙"})
check("需更新评估下通用动作提交送栏被拦截", d.get("ok") is False and "需更新" in d.get("message", ""), json.dumps(d, ensure_ascii=False)[:300])
s, track = call("GET", f"/api/education/materials/{m5}/track")
check("拦截后未产生发布单/回执", len(track["orders"]) == 0 and len(track["receipts"]) == 0, "")

# B. 栏目已收下但反馈时评估变为需更新：不出回执、交付仍未反馈
t4 = make_ta("闸门B评估")
m6 = make_mat("【闸门B】反馈时失效稿件", t4)
s, d = call("POST", f"/api/education/materials/{m6}/submit", {"operator": "张凤龙", "basis_assessment_id": t4})
check("B 稿送栏成功", d.get("ok"), d.get("message"))
s, d = call("POST", "/api/education/column/intake", {"material_id": m6, "accepted": True})
did = d["delivery"]["id"]
check("栏目收下", d.get("ok"), d.get("message"))
call("POST", f"/api/threat_assessment/{t4}/actions", {"action": "申请更新", "operator": "李雪茹"})
s, d = call("POST", f"/api/education/column/deliveries/{did}/feedback", {"result": "published"})
check("反馈出回执时评估失效 → 拦截", d.get("ok") is False and ("失效" in d.get("message", "") or "需更新" in d.get("message", "")),
      json.dumps(d, ensure_ascii=False)[:300])
s, det = call("GET", f"/api/education/column/deliveries/{did}")
check("交付仍保持未反馈，可在评估恢复后重试", det["feedback_status"] == "未反馈" and not det.get("receipt_no"),
      f"{det['feedback_status']}/{det.get('receipt_no')}")
s, track = call("GET", f"/api/education/materials/{m6}/track")
check("未生成可用回执", len([r for r in track["receipts"] if r.get("status") == "可用"]) == 0, "")

print(f"\n闸门补充核验：PASS={PASS} FAIL={FAIL}")
raise SystemExit(1 if FAIL else 0)
