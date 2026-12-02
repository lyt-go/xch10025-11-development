#!/usr/bin/env python3
"""端到端核验：宣教发布交接 + 对外宣教栏冲突 + 评估版本失效/更正范围。

仅用标准库；对正在 127.0.0.1:8000 运行的后端按题目场景逐步操作并断言。
"""
import json
import sys
import urllib.request
import urllib.error
import urllib.parse

BASE = "http://127.0.0.1:8000"
PASS = 0
FAIL = 0


def call(method, path, body=None):
    url = BASE + path
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"_raw": raw}


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        print(f"  ❌ {name} -- {detail}")


def must_ok(name, status, data):
    check(name, status == 200 and data.get("ok") is True,
          f"status={status} data={json.dumps(data, ensure_ascii=False)[:500]}")
    return data


def action(module, eid, act, operator="", values=None):
    return call("POST", f"/api/{module}/{eid}/actions",
                {"action": act, "operator": operator, "values": values or {}})


def create_material(name, theme, maker, basis_id, date="2026-12-02"):
    status, data = call("POST", "/api/public_education", {"values": {
        "资料名称": name, "宣教主题": theme, "目标受众": "社会公众",
        "资料形式": "图文+短视频", "发布日期": date, "制作人": maker,
        "使用次数": "0", "备注说明": "E2E 核验稿件", "采用评估编号": str(basis_id),
    }})
    check(f"登记资料「{name}」", status == 200 and data.get("ok"), json.dumps(data, ensure_ascii=False)[:300])
    return data["entry"]


def create_assessment(name_obj, threat_type="人兽冲突"):
    status, data = call("POST", "/api/threat_assessment", {"values": {
        "评估对象": name_obj, "威胁类别": threat_type, "威胁程度": "中",
        "影响范围": "E2E核验区域", "缓解建议": "加强巡护+生态补偿+社区宣教",
        "评估人": "李雪茹", "评估日期": "2026-12-01", "备注说明": "E2E 核验签发记录",
    }})
    check(f"登记评估「{name_obj}」", status == 200 and data.get("ok"), json.dumps(data, ensure_ascii=False)[:300])
    t = data["entry"]
    s, d = action("threat_assessment", t["id"], "开始评估", "李雪茹")
    check("评估开始", d.get("ok"), json.dumps(d, ensure_ascii=False)[:300])
    s, d = action("threat_assessment", t["id"], "签发报告", "李雪茹")
    check("评估首次签发 v1", d.get("ok") and d["entry"].get("version") == 1,
          json.dumps(d, ensure_ascii=False)[:400])
    return t["id"]


def receipts_of(mid):
    s, track = call("GET", f"/api/education/materials/{mid}/track")
    return track


print("=" * 70)
print("准备：两份同主题（人兽冲突）不同签发记录 T1 / T2")
print("=" * 70)
t1 = create_assessment("E2E场景一·迁徙通道威胁")
t2 = create_assessment("E2E场景二·荒漠冲突威胁")

print("\n" + "=" * 70)
print("场景一：甲已送栏目、栏目收下但不反馈；交接给乙后重复送出被阻断")
print("=" * 70)
m1 = create_material("【E2E场景一】甲的正式稿·藏羚羊", "人兽冲突缓解", "张凤龙", t1)
m1id, ms1 = m1["id"], m1["原稿编号"]
check("新稿自动生成原稿编号 JY2026xxxx", isinstance(ms1, str) and ms1.startswith("JY2026"), ms1)

s, d = call("POST", f"/api/education/materials/{m1id}/submit",
            {"operator": "张凤龙", "basis_assessment_id": t1})
must_ok("甲提交正式稿到对外宣教栏", s, d)
o1 = d["order"]
check("发布单状态=已送栏待受理", o1["status"] == "已送栏待受理", o1["status"])
check("发布单记录依据 T1 v1", o1["basis"]["assessment_id"] == t1 and o1["basis"]["version"] == 1,
      json.dumps(o1["basis"], ensure_ascii=False))

s, d = call("POST", "/api/education/column/intake", {
    "material_id": m1id, "accepted": True,
    "note": "对外宣教栏收下甲的正式稿，暂时不向工作台反馈"})
must_ok("栏目登记收下（不反馈）", s, d)
d1 = d["delivery"]
check("栏目交付单受理状态=已收下", d1["accept_status"] == "已收下", d1["accept_status"])
check("栏目交付单反馈状态=未反馈", d1["feedback_status"] == "未反馈", d1["feedback_status"])
check("栏目实际看到的原稿编号与工作台一致", d1["seen_manuscript_no"] == ms1 == d1["manuscript_no"],
      f"{d1['seen_manuscript_no']} vs {ms1}")

s, d = call("POST", "/api/education/handovers", {
    "material_id": m1id, "from_owner": "张凤龙", "to_owner": "李雪茹",
    "note": "甲把本次发布交接给乙"})
must_ok("甲→乙 发起宣教发布交接并即时生效", s, d)
h1 = d["handover"]
h1id = h1["id"]
check("交接单状态=已生效", h1["status"] == "已生效", h1["status"])
check("交接后资料负责人变更为乙", d["material"]["publish_owner"] == "李雪茹", d["material"].get("publish_owner"))

s, d = action("public_education", m1id, "提交送栏", "张凤龙")
check("交接生效后甲不能再发起新的发布（通用动作）",
      d.get("ok") is False and "不能再发起" in d.get("message", ""), json.dumps(d, ensure_ascii=False)[:300])

s, d = call("POST", f"/api/education/handovers/{h1id}/send", {"operator": "李雪茹"})
check("乙接手同稿尝试发出 → 被阻断(ok=false)", s == 200 and d.get("ok") is False,
      json.dumps(d, ensure_ascii=False)[:400])
blk = d.get("block", {})
check("阻断闸门=栏目已收件 column_already_accepted", blk.get("gate") == "column_already_accepted",
      json.dumps(blk, ensure_ascii=False)[:300])
check("阻断原因点明栏目已收下且含原稿编号",
      ms1 in d.get("message", "") and "不能再次送出" in d.get("message", ""), d.get("message", ""))
check("阻断响应带回栏目交付详情（可核对原稿编号）",
      d.get("column_delivery", {}).get("delivery_no") == d1["delivery_no"]
      and d["column_delivery"].get("seen_manuscript_no") == ms1,
      json.dumps(d.get("column_delivery"), ensure_ascii=False)[:300])

s, detail = call("GET", f"/api/education/column/deliveries/{d1['id']}")
check("栏目交付详情可核对实际看到的原稿编号",
      detail.get("seen_manuscript_no") == ms1 and detail.get("accepted") is True,
      json.dumps(detail, ensure_ascii=False)[:300])

s, track = call("GET", f"/api/education/materials/{m1id}/track")
hview = next((h for h in track["handovers"] if h["id"] == h1id), None)
check("甲的旧页追踪到交接单与阻断/未办结原因",
      hview is not None and hview.get("last_block", {}).get("gate") == "column_already_accepted",
      json.dumps(hview.get("last_block") if hview else None, ensure_ascii=False))
check("甲的原发布单仍在（栏目已收下待反馈）",
      any(o["id"] == o1["id"] and o["status"] == "栏目已收下待反馈" for o in track["orders"]), "")

s, d = call("POST", f"/api/education/column/deliveries/{d1['id']}/feedback", {"result": "published"})
must_ok("栏目随后反馈发布结果", s, d)
r1 = d["receipt"]
check("场景一回执实际办理人=甲(张凤龙)", r1["handler"] == "张凤龙", r1.get("handler"))
check("场景一回执为直接发布回执且状态可用", r1["receipt_kind"] == "发布回执" and r1["status"] == "可用",
      r1.get("receipt_kind"))
check("旧凭据保留依据 T1 v1", r1["basis"]["assessment_id"] == t1 and r1["basis"]["version"] == 1,
      json.dumps(r1["basis"], ensure_ascii=False))
check("旧凭据保留发布内容快照（资料名/主题/受众）",
      r1["content"]["资料名称"] == "【E2E场景一】甲的正式稿·藏羚羊"
      and r1["content"]["宣教主题"] == "人兽冲突缓解", json.dumps(r1["content"], ensure_ascii=False))
check("栏目侧实际发布人=甲", d["delivery"]["column_publisher"] == "张凤龙", d["delivery"].get("column_publisher"))
check("资料状态=已发布且发布办理人=甲",
      d["material"]["status"] == "已发布" and d["material"].get("发布办理人") == "张凤龙",
      f"{d['material']['status']}/{d['material'].get('发布办理人')}")

s, board = call("GET", "/api/education/board")
col_d1 = next(x for x in board["column_deliveries"] if x["id"] == d1["id"])
rcpt1 = next(x for x in board["receipts"] if x["id"] == r1["id"])
check("栏目台账与工作台回执的实际发布人一致（均为甲）",
      col_d1["column_publisher"] == "张凤龙" and rcpt1["handler"] == "张凤龙", "")

track = receipts_of(m1id)
usable = [r for r in track["receipts"] if r.get("status") == "可用"]
check("同一稿件这次发布最多一份可用回执（场景一）", len(usable) == 1, f"count={len(usable)}")

s, d2f = call("POST", f"/api/education/column/deliveries/{d1['id']}/feedback", {"result": "published"})
check("栏目重复反馈幂等，不产生新回执", d2f.get("receipt", {}).get("id") == r1["id"], json.dumps(d2f, ensure_ascii=False)[:200])
s, d = call("POST", f"/api/education/handovers/{h1id}/send", {"operator": "李雪茹"})
check("回执已存在后乙再次发出仍被阻断且不新增回执",
      d.get("ok") is False and d.get("block", {}).get("gate") == "receipt_exists",
      json.dumps(d, ensure_ascii=False)[:300])
track = receipts_of(m1id)
check("阻断后可用回执仍只有一份", len([r for r in track["receipts"] if r.get("status") == "可用"]) == 1, "")

print("\n" + "=" * 70)
print("场景二：甲提交但栏目未收下；支撑评估转需更新 → 乙暂不能发布；重签后乙办结")
print("=" * 70)
m2 = create_material("【E2E场景二】甲的稿·野骆驼", "人兽冲突缓解", "张凤龙", t2)
m2id, ms2 = m2["id"], m2["原稿编号"]

s, d = call("POST", f"/api/education/materials/{m2id}/submit", {"operator": "张凤龙", "basis_assessment_id": t2})
must_ok("场景二甲提交", s, d)
o2 = d["order"]

s, d = call("POST", "/api/education/column/intake", {
    "material_id": m2id, "accepted": False, "accept_status": "未收下",
    "note": "栏目核对后认为材料不全，没有收下甲的正式稿"})
must_ok("栏目登记未收下", s, d)
d2 = d["delivery"]
check("栏目交付结果=未收下", d2["accept_status"] == "未收下" and d2["accepted"] is False, d2["accept_status"])
check("甲的原发布单状态=栏目未受理（未办结原因落账）",
      d["order"]["status"] == "栏目未受理" and bool(d["order"].get("block_reason")),
      f"{d['order']['status']} / {d['order'].get('block_reason')}")

s, d = action("threat_assessment", t2, "申请更新", "李雪茹", {"note": "支撑报告数据需更新"})
check("支撑评估申请更新 → 需更新", d.get("ok") and d["entry"]["status"] == "需更新",
      json.dumps(d, ensure_ascii=False)[:300])

s, d = call("POST", "/api/education/handovers", {
    "material_id": m2id, "from_owner": "张凤龙", "to_owner": "李雪茹", "note": "场景二交接"})
must_ok("场景二交接生效", s, d)
h2id = d["handover"]["id"]

s, d = call("POST", f"/api/education/handovers/{h2id}/send", {"operator": "李雪茹"})
check("评估需更新时乙暂不能发布 → 阻断", d.get("ok") is False, json.dumps(d, ensure_ascii=False)[:300])
check("阻断闸门=评估需更新 assessment_needs_update",
      d.get("block", {}).get("gate") == "assessment_needs_update", json.dumps(d.get("block"), ensure_ascii=False)[:300])
check("阻断原因明确「需更新…不得凭它发布」",
      "需更新" in d.get("message", "") and "不得" in d.get("message", ""), d.get("message", ""))

s, track = call("GET", f"/api/education/materials/{m2id}/track")
h2view = next(h for h in track["handovers"] if h["id"] == h2id)
check("交接单留存评估阻断原因", h2view.get("last_block", {}).get("gate") == "assessment_needs_update", "")
o2view = next(o for o in track["orders"] if o["id"] == o2["id"])
check("甲旧页能找到原操作未办结原因（栏目未受理）",
      o2view["status"] == "栏目未受理" and o2view.get("block_reason"), "")

s, d = action("threat_assessment", t2, "签发报告", "李雪茹")
check("取得有效评估：重新签发 → 已签发 v2",
      d.get("ok") and d["entry"]["status"] == "已签发" and d["entry"].get("version") == 2,
      json.dumps(d.get("entry", {}), ensure_ascii=False)[:300])

s, d = call("POST", f"/api/education/handovers/{h2id}/send", {"operator": "李雪茹"})
must_ok("有效评估后乙用同一交接继续送出", s, d)
o3 = d["order"]
check("乙的发布单来源=handover 并关联交接单",
      o3["source"] == "handover" and o3["handover_id"] == h2id, o3.get("source"))
check("乙的发布单续接甲的原单 parent_order_id", o3.get("parent_order_id") == o2["id"], str(o3.get("parent_order_id")))
check("乙的发布单依据更新为 T2 v2", o3["basis"]["assessment_id"] == t2 and o3["basis"]["version"] == 2,
      json.dumps(o3["basis"], ensure_ascii=False))
check("发布单办理人=乙(李雪茹)", o3["handler"] == "李雪茹", o3.get("handler"))

s, d = call("POST", "/api/education/column/intake", {"material_id": m2id, "accepted": True, "note": "栏目收下乙重送稿"})
must_ok("栏目收下乙的重送稿", s, d)
d3 = d["delivery"]
check("新栏目交付关联到乙的发布单 O3", d3["order_id"] == o3["id"], f"{d3['order_id']} vs {o3['id']}")
check("原稿编号仍为同一 ms2", d3["seen_manuscript_no"] == ms2, d3.get("seen_manuscript_no"))

s, d = call("POST", f"/api/education/column/deliveries/{d3['id']}/feedback", {"result": "published"})
must_ok("栏目反馈乙稿件发布", s, d)
r2 = d["receipt"]
check("场景二回执能看出实际发布由乙(李雪茹)办理", r2["handler"] == "李雪茹", r2.get("handler"))
check("回执类型=交接发布回执且带交接单号",
      r2["receipt_kind"] == "交接发布回执" and r2["handover_id"] == h2id, r2.get("receipt_kind"))
check("回执依据=T2 v2（哪个版本被使用）", r2["basis"]["assessment_id"] == t2 and r2["basis"]["version"] == 2,
      json.dumps(r2["basis"], ensure_ascii=False))
check("交接单办结并关联回执", d["handover"]["status"] == "已办结" and d["handover"]["receipt_id"] == r2["id"],
      d["handover"].get("status"))
check("资料最终已发布、办理人=乙", d["material"]["status"] == "已发布" and d["material"].get("发布办理人") == "李雪茹", "")

s, adp = call("GET", f"/api/threat_assessment/{t2}/adoptions")
check("威胁评估页（别名路径）读取实际引用",
      s == 200 and isinstance(adp.get("adoptions"), list),
      f"status={s} data={json.dumps(adp, ensure_ascii=False)[:300]}")
cites_m2 = [c for c in adp["adoptions"] if c["material_id"] == m2id]
versions = sorted(int(c["version"]) for c in cites_m2)
check("T2 引用台账含 M2 的 v1（甲送栏）与 v2（乙办结）", versions == [1, 2], str(versions))
cur = [c for c in cites_m2 if int(c["version"]) == 2][0]
check("威胁评估可核对 v2 被场景二资料使用", cur["manuscript_no"] == ms2 and cur["material_name"].startswith("【E2E场景二】"),
      json.dumps(cur, ensure_ascii=False)[:300])
s, adp2 = call("GET", f"/api/education/threats/{t2}/adoptions")
check("教育前缀下的评估引用接口同样可用", adp2.get("assessment", {}).get("id") == t2, "")

track = receipts_of(m2id)
check("场景二同一稿件仅一份可用回执", len([r for r in track["receipts"] if r.get("status") == "可用"]) == 1, "")

print("\n" + "=" * 70)
print("场景四：评估受理更正只把采用该版的资料纳入复核；同主题另一报告资料不动")
print("=" * 70)
m3 = create_material("【E2E场景四】采用T1版的资料", "人兽冲突缓解", "张凤龙", t1)
s, d = call("POST", f"/api/education/materials/{m3['id']}/submit", {"operator": "张凤龙", "basis_assessment_id": t1})
must_ok("M3 送栏（采用 T1 v1）", s, d)
m3id = m3["id"]

m4 = create_material("【E2E场景四】同主题用T2另一报告的资料", "人兽冲突缓解", "张凤龙", t2)
s, d = call("POST", f"/api/education/materials/{m4['id']}/submit", {"operator": "张凤龙", "basis_assessment_id": t2})
must_ok("M4 送栏（采用 T2 v2，另一报告）", s, d)
m4id = m4["id"]
s, track4_before = call("GET", f"/api/education/materials/{m4id}/track")
m4_status_before = track4_before["material"]["status"]
m4_review_before = track4_before["material"].get("复核状态", "")

s, d = call("POST", f"/api/education/threats/{t1}/correction",
            {"operator": "李雪茹", "note": "受理更正 T1：补充最新巡护与围栏数据"})
must_ok("T1 评估受理更正", s, d)
swept_ids = sorted(x["material_id"] for x in d["swept"])
check("更正 sweep 纳入采用 T1 v1 的 M1 与 M3",
      m1id in swept_ids and m3id in swept_ids and m4id not in swept_ids, str(swept_ids))
check("更正批次号生成", d["correction"]["batch_no"].startswith(f"GZ-T{t1}-"), d["correction"].get("batch_no"))
check("T1 更正后状态=评估中", d["assessment"]["status"] == "评估中", d["assessment"].get("status"))

s, adp_t1 = call("GET", f"/api/education/threats/{t1}/adoptions")
state_m3 = [c for c in adp_t1["adoptions"] if c["material_id"] == m3id][0]["review_state"]
state_m1 = [c for c in adp_t1["adoptions"] if c["material_id"] == m1id][0]["review_state"]
check("T1 页可见 M3/M1 引用并被置为待复核", state_m3 == "待复核" and state_m1 == "待复核",
      f"M3={state_m3}, M1={state_m1}")

s, track4 = call("GET", f"/api/education/materials/{m4id}/track")
m4_after = track4["material"]
m4_cite_aid = {c["assessment_id"] for c in track4["citations"]}
m4_review_rows = [r for r in track4["reviews"]]
check("同主题但用另一报告 T2 的 M4 状态维持原状态",
      m4_after["status"] == m4_status_before == "发布中"
      and m4_after.get("复核状态", "") == m4_review_before == ""
      and m4_cite_aid == {t2} and not m4_review_rows,
      f"status {m4_status_before}->{m4_after['status']}, 复核={m4_after.get('复核状态')}, cites={m4_cite_aid}, reviews={len(m4_review_rows)}")

s, d = call("POST", f"/api/education/threats/{t1}/reviews",
            {"material_id": m3id, "conclusion": "需复核", "reviewer": "李雪茹", "note": "采用旧版，须按更正版复核"})
must_ok("评估员对 M3 登记「需复核」", s, d)
check("M3 引用结论=需复核，资料复核状态同步",
      d["citation"]["review_state"] == "需复核" and d["material"]["复核状态"] == "需复核"
      and d["material"]["abnormal"] is True, "")

s, d = call("POST", f"/api/education/threats/{t1}/reviews",
            {"material_id": m1id, "conclusion": "可维持", "reviewer": "李雪茹", "note": "旧回执凭据完整，发布内容可维持"})
must_ok("评估员对已发布的 M1 登记「可维持」", s, d)
s, track1 = call("GET", f"/api/education/materials/{m1id}/track")
m1_after = track1["material"]
r1_after = [r for r in track1["receipts"] if r["id"] == r1["id"]][0]
check("登记可维持后 M1 仍为已发布、旧回执办理人/依据版本不变",
      m1_after["status"] == "已发布" and m1_after.get("复核状态") == "可维持"
      and r1_after["handler"] == "张凤龙" and r1_after["basis"]["version"] == 1, "")

# 通用动作路径：受理更正 T2（走 /api/threat_assessment/{id}/actions），范围应只含 T2 各版引用
s, d = action("threat_assessment", t2, "受理更正", "陈小东", {"note": "通用动作触发 T2 更正"})
check("通用动作「受理更正」可用", d.get("ok"), json.dumps(d, ensure_ascii=False)[:300])
s, adp_t2 = call("GET", f"/api/threat_assessment/{t2}/adoptions")
t2_pending = sorted({c["material_id"] for c in adp_t2["adoptions"] if c["review_state"] == "待复核"})
check("T2 更正只纳入采用 T2 的 M2/M4，不波及 T1 的 M3",
      set(t2_pending) == {m2id, m4id}, str(t2_pending))

# 通用动作路径：发起交接（values.to_owner）
s, d = action("public_education", m3id, "发起交接", "张凤龙", {"to_owner": "王国栋", "note": "通用动作发起"})
check("通用动作「发起交接」带 values.to_owner 可用", d.get("ok"), json.dumps(d, ensure_ascii=False)[:300])
s, board = call("GET", "/api/education/board?role=" + urllib.parse.quote("王国栋"))
check("乙（王国栋）工作台 incoming 能看到可接手稿件 M3",
      any(h.get("material_id") == m3id and h.get("to_owner") == "王国栋" for h in board["incoming"]),
      json.dumps([(h.get("handover_no"), h.get("to_owner")) for h in board["incoming"]], ensure_ascii=False))

print("\n" + "=" * 70)
print(f"核验结果：PASS={PASS}  FAIL={FAIL}")
print("=" * 70)
sys.exit(1 if FAIL else 0)
