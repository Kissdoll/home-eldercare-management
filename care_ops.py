"""Community day-to-day operations. Money is in integer fen, dates in Beijing time."""

from datetime import datetime, date, timedelta
import re
import secrets

from v2_features import FeatureError, LOCAL_TIME, clean_str, clean_int
from order_chat import decode_chat_image, send_message

FLAGS = ("精神状态变化", "步态行动变化", "居家隐患", "饮食或服药变化", "无人应门")


def require(test, message="无权操作此记录。", status=403):
    if not test:
        raise FeatureError(status, message)


def rows(db, sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]


def authorized(db, user, eid, health=False):
    if user["role"] == "admin":
        return True
    if user["role"] == "elder":
        return bool(
            db.execute(
                "SELECT 1 FROM elders WHERE id=? AND user_id=?", (eid, user["id"])
            ).fetchone()
        )
    if user["role"] != "family":
        return False
    access = db.execute(
        """SELECT * FROM elder_access WHERE elder_id=? AND user_id=?
                           AND consent_status IN ('active','pending_verify')""",
        (eid, user["id"]),
    ).fetchone()
    return bool(access and access["can_view_health" if health else "can_book"])


def quiet_warning(db, eid, slot):
    pref = db.execute(
        "SELECT * FROM care_preferences WHERE elder_id=?", (eid,)
    ).fetchone()
    if not pref or not pref["quiet_from"]:
        return ""
    start, end = pref["quiet_from"], pref["quiet_to"]
    if slot[11:] <= end and f"{int(slot[11:13]) + 1:02}:00" >= start:
        return f"接近或占用勿扰时间 {start}–{end}，请先征得老人同意"
    return ""


def allowance(db, eid, name, day, exclude=0):
    limit = re.search(
        r"每(月|周)限\s*(\d+)\s*次",
        db.execute("SELECT price_hint FROM services WHERE name=?", (name,)).fetchone()[
            0
        ],
    )
    if not limit:
        return None
    d = date.fromisoformat(day)
    if limit[1] == "月":
        start = d.replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1)
    else:
        start = d - timedelta(days=d.weekday())
        end = start + timedelta(days=7)
    used = db.execute(
        """SELECT COUNT(*) FROM orders o JOIN services s ON s.id=o.service_id
        LEFT JOIN visits v ON v.order_id=o.id WHERE elder_id=? AND s.name=? AND o.id<>?
        AND slot>=? AND slot<? AND status NOT IN ('cancelled','rejected') AND coalesce(v.outcome,'')<>'failed'""",
        (eid, name, exclude, start.isoformat(), end.isoformat()),
    ).fetchone()[0]
    return dict(
        period=limit[1],
        limit=int(limit[2]),
        used=used,
        left=max(0, int(limit[2]) - used),
    )


def check_quota(db, eid, sid, slot, exclude=0):
    name = db.execute(
        "SELECT name,required_skill FROM services WHERE id=?", (sid,)
    ).fetchone()[0]
    quota = allowance(db, eid, name, slot[:10], exclude)
    if quota and not quota["left"]:
        raise FeatureError(
            409,
            f"{name}本{quota['period']}免费额度已用完。请换期或联系社区确认自费报价，未自动扣费。",
        )


def record_observation(db, oid, payload):
    flags = payload.get("flags", [])
    require(
        isinstance(flags, list) and all(x in FLAGS for x in flags),
        "观察选项无效。",
        400,
    )
    db.execute(
        "INSERT INTO observations(order_id,flags) VALUES(?,?)",
        (oid, "、".join(dict.fromkeys(flags))),
    )


def attention(db, user):
    result = []
    for elder in db.execute(
        "SELECT DISTINCT e.id,e.name FROM observations a JOIN orders o ON a.order_id=o.id JOIN elders e ON e.id=o.elder_id"
    ):
        if not authorized(db, user, elder["id"], True):
            continue
        recent = rows(
            db,
            """SELECT a.* FROM observations a JOIN orders o ON a.order_id=o.id WHERE o.elder_id=?
            ORDER BY a.recorded DESC,a.rowid DESC LIMIT 3""",
            (elder["id"],),
        )
        if len(recent) < 2 or not recent[0]["flags"]:
            continue
        if recent[1]["flags"] or sum("无人应门" in a["flags"] for a in recent) >= 2:
            result.append(dict(name=elder["name"], recent=recent))
    return result


def expense(db, user, order, payload):
    oid = order["id"]
    wid = order["worker_id"]
    require(
        order["status"] in ("accepted", "submitted") and order["outcome"] != "failed",
        "当前服务状态不允许提交确认单。",
        409,
    )
    if payload.get("card_id"):
        require(
            user["role"] in ("elder", "family")
            and authorized(db, user, order["elder_id"])
        )
        if payload.get("dispute") is True:
            cid = clean_int(payload, "card_id")
            require(
                db.execute(
                    """INSERT OR IGNORE INTO disputed_expenses(card_id,actor)
                SELECT id,? FROM expense_cards WHERE id=? AND order_id=? AND worker_id=? AND accepted_by IS NULL""",
                    (user["id"], cid, oid, wid),
                ).rowcount,
                "此项已处理或已失效。",
                409,
            )
            send_message(
                db,
                user,
                (oid, f"visit-{wid}"),
                {
                    "body": f"第 {cid} 号确认单有异议，未计入费用，请重新核对。",
                    "request_id": secrets.token_hex(16),
                },
            )
            return {}
        res = db.execute(
            """UPDATE expense_cards SET accepted_by=? WHERE id=? AND order_id=?
                    AND worker_id=? AND accepted_by IS NULL AND id NOT IN (SELECT card_id FROM disputed_expenses)""",
            (user["id"], clean_int(payload, "card_id"), oid, wid),
        )
        require(res.rowcount, "此项已确认或已失效。", 409)
        text = f"已确认第 {payload['card_id']} 号现场确认单"
    else:
        require(user["role"] == "worker" and user["id"] == wid)
        kind = payload.get("kind")
        require(kind in ("代买预估", "代买小票", "现场加项"), "无效类型。", 400)
        cents = payload.get("cents")
        require(
            type(cents) is int and 0 <= cents <= 999999,
            "金额应在 0 至 9999.99 元之间。",
            400,
        )
        desc = clean_str(payload, "description", 120, True)
        photo = ""
        if kind == "代买小票":
            require(
                db.execute(
                    """SELECT 1 FROM expense_cards WHERE order_id=? AND worker_id=? AND kind='代买预估'
                        AND accepted_by IS NOT NULL""",
                    (oid, wid),
                ).fetchone(),
                "请先让老人或家属确认代买预估。",
                409,
            )
            photo = payload.get("receipt")
            decode_chat_image(photo)
        cid = db.execute(
            """INSERT INTO expense_cards(order_id,worker_id,kind,description,cents,receipt)
                    VALUES (?,?,?,?,?,?)""",
            (oid, wid, kind, desc, cents, photo),
        ).lastrowid
        text = f"第 {cid} 号{kind} · {desc} · {cents / 100:.2f} 元，请在会话上方核对。"
    send_message(
        db,
        user,
        (oid, f"visit-{wid}"),
        {"body": text, "request_id": secrets.token_hex(16)},
    )
    return {}


def operations(db, user, method, path, payload, query):
    admin = user["role"] == "admin"
    uid = user["id"]
    now = datetime.now(LOCAL_TIME)
    today = now.date().isoformat()
    if method == "GET":
        if path == "availability":
            eid, sid = (
                int(query.get(k, ["0"])[0])
                if re.fullmatch("[0-9]{1,12}", query.get(k, ["0"])[0])
                else 0
                for k in ("elder", "service")
            )
            require(authorized(db, user, eid))
            day = query.get("day", [""])[0]
            try:
                require(date.fromisoformat(day).isoformat() == day, "日期无效。", 400)
            except ValueError:
                raise FeatureError(400, "日期无效。")
            service = db.execute(
                "SELECT name,required_skill FROM services WHERE id=?", (sid,)
            ).fetchone()
            require(service, "服务不存在。", 404)
            occupied = [
                r[0]
                for r in db.execute(
                    """SELECT substr(slot,12) FROM orders
                WHERE elder_id=? AND substr(slot,1,10)=? AND status NOT IN ('rejected','cancelled')""",
                    (eid, day),
                )
            ]
            workers = {
                w["user_id"]
                for w in db.execute("SELECT user_id,skills FROM worker_profiles")
                if not service[1]
                or service[1] == "通用"
                or service[1] in w["skills"].split(",")
            }
            booked = rows(
                db,
                """SELECT worker_id,substr(slot,12) AS hour FROM orders
                WHERE substr(slot,1,10)=? AND status IN ('assigned','accepted','submitted','closed')""",
                (day,),
            )
            full = [
                f"{h:02}:00"
                for h in range(8, 18)
                if not workers.difference(
                    b["worker_id"] for b in booked if b["hour"] == f"{h:02}:00"
                )
            ]
            warnings = {
                f"{i:02}:00": quiet_warning(db, eid, f"{day}T{i:02}:00")
                for i in range(8, 18)
            }
            return dict(
                occupied=occupied,
                full=full,
                warnings=warnings,
                quota=allowance(db, eid, service[0], day),
            )
        if path == "audit":
            require(user["role"] in ("elder", "family"))
            return [
                r
                for r in rows(
                    db,
                    """SELECT b.*,e.name AS elder,u.name,u.role FROM brief_reads b
                JOIN elders e ON b.elder_id=e.id JOIN users u ON b.actor=u.id ORDER BY b.id DESC""",
                )
                if authorized(db, user, r["elder_id"], True)
            ][:100]
        if path == "report":
            return report(db, user, query.get("month", [today[:7]])[0], today)
        if path == "alerts":
            require(user["role"] != "worker")
            return attention(db, user)
    elif method == "POST":
        if path == "subsidy":
            require(admin)
            eid = clean_int(payload, "id")
            month = clean_str(payload, "month", 7, True)
            status = payload.get("status")
            require(
                re.fullmatch(r"[1-9][0-9]{3}-(0[1-9]|1[0-2])", month)
                and status in ("符合", "不符合", "待核实")
                and db.execute("SELECT 1 FROM elders WHERE id=?", (eid,)).fetchone(),
                "请核对服务对象、月份与核实结果。",
                400,
            )
            db.execute(
                "INSERT OR REPLACE INTO subsidy_reviews(elder_id,month,status,actor) VALUES(?,?,?,?)",
                (eid, month, status, uid),
            )
            return {}
        if path == "quick":
            require(admin)
            name = clean_str(payload, "full_name", 40, True)
            phone = clean_str(payload, "phone", 24, True)
            require(
                re.fullmatch(r"[0-9 +()-]{6,24}", phone), "请填写有效联系电话。", 400
            )
            require(
                not db.execute(
                    "SELECT 1 FROM elder_profiles WHERE full_name=? AND phone=?",
                    (name, phone),
                ).fetchone(),
                "该姓名和电话已登记，请从服务对象中选择。",
                409,
            )
            eid = db.execute(
                "INSERT INTO elders(name,address,zone) VALUES(?,?,?)",
                (
                    clean_str(payload, "nickname", 40) or name,
                    clean_str(payload, "address", 160, True),
                    clean_str(payload, "zone", 40, True),
                ),
            ).lastrowid
            db.execute(
                "INSERT INTO elder_profiles(elder_id,full_name,phone) VALUES(?,?,?)",
                (eid, name, phone),
            )
            db.execute(
                "INSERT INTO care_preferences(elder_id,emergency,living_alone) VALUES(?,?,?)",
                (
                    eid,
                    clean_str(payload, "emergency", 80),
                    int(bool(payload.get("alone"))),
                ),
            )
            return dict(id=eid, name=name)
        if path == "reply":
            cid = clean_int(payload, "id")
            require(
                db.execute(
                    "SELECT 1 FROM complaints WHERE id=? AND reporter_id=? AND status='resolved'",
                    (cid, uid),
                ).fetchone()
            )
            answer = payload.get("answer")
            require(answer in ("满意", "需要再次回访"), "请选择反馈。", 400)
            require(
                db.execute(
                    "INSERT OR IGNORE INTO complaint_reply VALUES(?,?)", (cid, answer)
                ).rowcount,
                "已经反馈。",
                409,
            )
            if answer == "需要再次回访":
                db.execute(
                    "UPDATE complaints SET status='investigating',deadline_at=date('now','+8 hours','+2 days') WHERE id=?",
                    (cid,),
                )
            return {}
        if path == "follow":
            require(admin)
            oid = clean_int(payload, "id")
            require(
                db.execute(
                    "UPDATE observations SET followup=? WHERE order_id=?",
                    (clean_str(payload, "note", 240, True), oid),
                ).rowcount
            )
            return {}
        if path == "call":
            require(admin)
            eid = clean_int(payload, "id")
            require(db.execute("SELECT 1 FROM elders WHERE id=?", (eid,)).fetchone())
            db.execute(
                "INSERT INTO care_calls(elder_id,actor,note) VALUES(?,?,?)",
                (eid, uid, clean_str(payload, "note", 240, True)),
            )
            return {}
        if path == "change":
            pid = clean_int(payload, "id")
            plan = db.execute(
                "SELECT * FROM recurring_plans WHERE id=?", (pid,)
            ).fetchone()
            require(plan and authorized(db, user, plan["elder_id"]))
            original = clean_str(payload, "original", 16, True)
            new = clean_str(payload, "replacement", 16)
            try:
                d = datetime.fromisoformat(original)
                require(
                    plan["start_date"] <= original[:10] <= plan["end_date"]
                    and original[11:] == plan["hour"]
                    and str(d.isoweekday()) in plan["weekdays"].split(",")
                    and d > now.replace(tzinfo=None)
                    and original == d.strftime("%Y-%m-%dT%H:%M"),
                    "请选择计划内的未来日期。",
                    400,
                )
                if new:
                    nd = datetime.fromisoformat(new)
                    require(
                        new == nd.strftime("%Y-%m-%dT%H:00")
                        and 8 <= nd.hour <= 17
                        and now.replace(tzinfo=None)
                        < nd
                        <= now.replace(tzinfo=None) + timedelta(days=30)
                        and plan["start_date"] <= new[:10] <= plan["end_date"],
                        "改期须在计划内未来 30 天的 8 至 17 点整点。",
                        400,
                    )
                    require(
                        new == original
                        or new[11:] != plan["hour"]
                        or str(nd.isoweekday()) not in plan["weekdays"].split(","),
                        "与原计划的其他日期重叠。",
                        409,
                    )
                    require(
                        not db.execute(
                            "SELECT 1 FROM plan_changes WHERE plan_id=? AND original<>? AND replacement=?",
                            (pid, original, new),
                        ).fetchone(),
                        "与其他改期重叠。",
                        409,
                    )
                    check_quota(db, plan["elder_id"], plan["service_id"], new)
            except ValueError:
                raise FeatureError(400, "排期日期无效。")
            old = db.execute(
                "SELECT replacement FROM plan_changes WHERE plan_id=? AND original=?",
                (pid, original),
            ).fetchone()
            require(
                not db.execute(
                    """SELECT 1 FROM orders WHERE plan_id=? AND slot IN (?,?) AND status NOT IN ('cancelled','rejected')""",
                    (pid, original, old[0] if old else original),
                ).fetchone(),
                "已有服务单，请从该单操作改约或取消。",
                409,
            )
            db.execute(
                "INSERT OR REPLACE INTO plan_changes VALUES(?,?,?)",
                (pid, original, new),
            )
            return {}
    raise FeatureError(404, "未找到对应操作。")


def report(db, user, month, today):
    require(user["role"] != "worker")
    require(re.fullmatch(r"[1-9]\d{3}-(0[1-9]|1[0-2])", month), "请选择正确月份。", 400)
    people = [
        dict(r)
        for r in db.execute("SELECT id,name FROM elders")
        if authorized(db, user, r["id"])
    ]
    ids = {e["id"] for e in people}
    eligibility = dict(
        db.execute(
            "SELECT elder_id,status FROM subsidy_reviews WHERE month=?", (month,)
        )
    )
    for person in people:
        person["subsidy"] = eligibility.get(person["id"], "待核实")
    bills = rows(
        db,
        """SELECT o.id,o.slot,o.status,o.elder_id,e.name AS elder,e.zone,coalesce(nullif(o.custom_service_name,''),s.name) AS name,s.price_hint,
        v.outcome, f.source, (SELECT sum(cents) FROM expense_cards c WHERE c.order_id=o.id
        AND c.worker_id=o.worker_id AND c.kind<>'代买预估' AND c.accepted_by IS NOT NULL) AS extra
        FROM orders o JOIN elders e ON o.elder_id=e.id JOIN services s ON o.service_id=s.id
        LEFT JOIN visits v ON v.order_id=o.id LEFT JOIN service_feedback f ON f.order_id=o.id
        WHERE substr(o.slot,1,7)=? ORDER BY o.slot,o.id""",
        (month,),
    )
    bills = [b for b in bills if b["elder_id"] in ids]
    for b in bills:
        hint = b["price_hint"]
        base = re.search(r"(?:补贴后|配送费)\s*(\d+)\s*元|^(\d+)\s*元", hint)
        full = re.search(r"自费\s*(\d+)\s*元", hint)
        price = int(base[1] or base[2]) * 100 if base else (0 if "免" in hint else None)
        b["net"] = price
        b["grant"] = int(full[1]) * 100 - price if full and price is not None else None
        b["subsidy"] = eligibility.get(b["elder_id"], "待核实")
        if "补贴后" in hint and b["subsidy"] != "符合":
            if b["subsidy"] == "不符合":
                b.update(net=int(full[1]) * 100 if full else None, grant=0)
            else:
                b.update(net=None, grant=None)
        b["extra"] = b["extra"] or 0
        b["final"] = b["status"] == "closed" and b["outcome"] == "completed"
        if b["status"] in ("rejected", "cancelled") or b["outcome"] == "failed":
            b.update(net=None, grant=None)
    for e in people:
        e["quota"] = allowance(db, e["id"], "关爱探访", month + "-01")
    out = dict(bills=bills, people=people, today=today)
    if user["role"] == "admin":
        out["trend"] = rows(
            db,
            """WITH events AS (SELECT o.id, substr(slot,1,7) AS m,
            max(a.action='decline') AS declined,max(a.action='reassign') AS changed,
            (o.slot<strftime('%Y-%m-%dT%H:%M','now','+8 hours','-1 hour') AND
            o.status IN ('pending','approved','assigned','accepted')) AS late
            FROM orders o LEFT JOIN order_events a ON a.order_id=o.id
            WHERE substr(o.slot,1,7) BETWEEN substr(date(?,'-5 months'),1,7) AND ?
            GROUP BY o.id)
            SELECT m,count(*) AS n,sum(declined) AS declined,sum(changed) AS changed,sum(late) AS late
            FROM events GROUP BY m ORDER BY m DESC""",
            (month + "-01", month),
        )
        out["quiet"] = rows(
            db,
            """SELECT e.id,e.name,e.zone,ep.phone FROM elders e
            JOIN care_preferences p ON p.elder_id=e.id LEFT JOIN elder_profiles ep ON ep.elder_id=e.id
            WHERE p.living_alone=1 AND p.enrolled<=date(?,'-30 days')
            AND NOT EXISTS(SELECT 1 FROM orders o WHERE o.elder_id=e.id AND
            (date(o.updated_at,'+8 hours')>=date(?,'-30 days') OR
            (substr(o.slot,1,10)>=date(?,'-30 days') AND o.status NOT IN ('cancelled','rejected'))))
            AND NOT EXISTS(SELECT 1 FROM care_calls c WHERE c.elder_id=e.id AND date(c.called,'+8 hours')>=date(?,'-30 days'))
            AND NOT EXISTS(SELECT 1 FROM support_messages m WHERE m.sender_id=e.user_id AND date(m.created_at,'+8 hours')>=date(?,'-30 days'))""",
            (today,) * 5,
        )
        out["calls"] = rows(
            db,
            """SELECT e.name,c.note,c.called FROM care_calls c JOIN elders e ON e.id=c.elder_id
            WHERE strftime('%Y-%m',called,'+8 hours')=? ORDER BY c.id DESC""",
            (month,),
        )
    return out
