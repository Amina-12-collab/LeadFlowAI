import hmac
import json
import os
from datetime import date, datetime, timedelta
from functools import wraps
from flask import Flask, jsonify, render_template, request, redirect, url_for, session, flash, abort
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
from services.db import query, close_db, initialize
from services.ai import analyze_lead
from services.integrations import send_gmail, send_outgoing

load_dotenv()
app = Flask(__name__)
app.config.from_object("config.Config")
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
app.teardown_appcontext(close_db)
with app.app_context():
    initialize()
    if not query("SELECT id FROM users LIMIT 1", one=True):
        query("INSERT INTO users(name,email,password_hash) VALUES(%s,%s,%s)", (os.getenv("ADMIN_NAME", "Admin"), os.getenv("ADMIN_EMAIL", "admin@leadflow.local"), generate_password_hash(os.getenv("ADMIN_PASSWORD", "ChangeMe123!"))))

PRIORITIES = ("Hot", "Warm", "Cold")
STATUSES = ("New", "Contacted", "Interested", "Converted", "Lost")


def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith("/api/"):
                return jsonify(error="Authentication required"), 401
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapped


def record_activity(kind, description, lead_id=None):
    query("INSERT INTO activities(lead_id,type,description) VALUES(%s,%s,%s)", (lead_id, kind, description))


def lead_payload(data):
    name, email, message = (data.get(x, "").strip() for x in ("name", "email", "message"))
    if not name or not email or "@" not in email or not message:
        raise ValueError("Name, a valid email, and enquiry message are required.")
    priority = data.get("priority", "Warm")
    status = data.get("status", "New")
    if priority not in PRIORITIES or status not in STATUSES:
        raise ValueError("Choose a valid priority and status.")
    return (name, email, data.get("phone", "").strip(), data.get("company", "").strip(), data.get("service_required", "").strip(), message, priority, status, data.get("assigned_to", "").strip(), data.get("follow_up_date") or None)


@app.get("/login")
def login():
    if request.method == "POST":
        pass
    return render_template("login.html")


@app.post("/login")
def login_post():
    user = query("SELECT * FROM users WHERE email=%s", (request.form.get("email", "").strip().lower(),), one=True)
    if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
        session.clear(); session.permanent = True
        session.update(user_id=user["id"], user_name=user["name"], user_email=user["email"])
        return redirect(request.args.get("next") or url_for("dashboard"))
    flash("Email or password is incorrect.", "danger")
    return render_template("login.html"), 401


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/enquiry")
def public_enquiry():
    return render_template("public_enquiry.html")


@app.post("/enquiry")
def submit_enquiry():
    data = request.form
    try:
        values = lead_payload({**data, "priority": "Warm", "status": "New"})
    except ValueError as exc:
        flash(str(exc), "danger"); return render_template("public_enquiry.html"), 400
    lead_id = query("INSERT INTO leads(name,email,phone,company,service_required,message,priority,status,source) VALUES(%s,%s,%s,%s,%s,%s,'Warm','New','Website')", values[:6])
    query("INSERT INTO enquiries(lead_id,name,email,phone,company,service_required,message) VALUES(%s,%s,%s,%s,%s,%s,%s)", (lead_id, *values[:6]))
    record_activity("Enquiry", f"New website enquiry from {values[0]}", lead_id)
    try:
        result = analyze_lead({"name": values[0], "email": values[1], "company": values[3], "service_required": values[4], "message": values[5]})
        query("INSERT INTO ai_analysis(lead_id,summary,requirements,priority,reasoning,suggested_actions,generated_email,followup_message) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)", (lead_id, result["summary"], json.dumps(result["requirements"]), result["priority"], result["reasoning"], json.dumps(result["suggested_actions"]), result["generated_email"], result["followup_message"]))
        query("UPDATE leads SET priority=%s WHERE id=%s", (result["priority"], lead_id))
    except Exception as exc:
        app.logger.warning("Automatic AI analysis was unavailable for lead %s: %s", lead_id, exc)
    try:
        send_outgoing("lead.created", {"id": lead_id, "name": values[0], "email": values[1], "company": values[3], "service_required": values[4], "message": values[5], "created_at": datetime.utcnow().isoformat()})
    except Exception as exc:
        app.logger.warning("Outgoing webhook failed: %s", exc)
    return render_template("public_enquiry.html", success=True)


@app.get("/")
@login_required
def dashboard():
    stats = query("SELECT COUNT(*) total, SUM(status='New') new_count, SUM(priority='Hot') hot, SUM(priority='Warm') warm, SUM(priority='Cold') cold, SUM(status='Converted') converted FROM leads", one=True)
    followups = query("SELECT COUNT(*) n FROM followups WHERE status='Upcoming'", one=True)["n"]
    recent = query("SELECT * FROM leads ORDER BY created_at DESC LIMIT 7")
    activities = query("SELECT a.*,l.name lead_name FROM activities a LEFT JOIN leads l ON l.id=a.lead_id ORDER BY a.created_at DESC LIMIT 7")
    months = query("SELECT strftime('%Y-%m',created_at) month,COUNT(*) total FROM leads WHERE created_at >= date('now','-5 months') GROUP BY month ORDER BY month")
    if app.config["DATABASE_URL"] == "mysql":
        months = query("SELECT DATE_FORMAT(created_at,'%Y-%m') month,COUNT(*) total FROM leads WHERE created_at >= DATE_SUB(CURDATE(),INTERVAL 5 MONTH) GROUP BY month ORDER BY month")
    return render_template("dashboard.html", stats=stats, pending=followups, recent=recent, activities=activities, months=months)


@app.get("/leads")
@login_required
def leads_page():
    return render_template("leads.html", leads=query("SELECT * FROM leads ORDER BY created_at DESC LIMIT 100"))


@app.get("/enquiries")
@login_required
def enquiries_page():
    return render_template("enquiries.html", enquiries=query("SELECT * FROM enquiries ORDER BY created_at DESC LIMIT 100"))


@app.get("/analysis")
@login_required
def analysis_page():
    return render_template("analysis.html", analyses=query("SELECT a.*,l.name,l.company,l.email FROM ai_analysis a JOIN leads l ON l.id=a.lead_id ORDER BY a.analyzed_at DESC LIMIT 100"))


@app.get("/followups")
@login_required
def followups_page():
    items = query("SELECT f.*,l.name,l.email,l.company FROM followups f JOIN leads l ON l.id=f.lead_id ORDER BY f.due_date")
    return render_template("followups.html", followups=items, leads=query("SELECT id,name,email FROM leads ORDER BY name"))


@app.get("/emails")
@login_required
def emails_page():
    return render_template("emails.html", leads=query("SELECT id,name,email FROM leads ORDER BY name"), emails=query("SELECT * FROM email_logs ORDER BY created_at DESC LIMIT 100"))


@app.get("/reports")
@login_required
def reports_page():
    return render_template("reports.html")


@app.get("/settings")
@login_required
def settings_page():
    return render_template("settings.html")


@app.context_processor
def template_context():
    return {"today_label": datetime.now().strftime("%A, %B %d, %Y")}


@app.get("/api/dashboard")
@login_required
def dashboard_api():
    stats = query("SELECT COUNT(*) total,SUM(status='New') new_count,SUM(priority='Hot') hot,SUM(priority='Warm') warm,SUM(priority='Cold') cold,SUM(status='Converted') converted,SUM(status='Lost') lost FROM leads", one=True)
    stats["pending_followups"] = query("SELECT COUNT(*) n FROM followups WHERE status='Upcoming'", one=True)["n"]
    return jsonify(stats)


@app.get("/api/reports")
@login_required
def reports_api():
    monthly = query("SELECT strftime('%Y-%m',created_at) month,COUNT(*) total FROM leads GROUP BY month ORDER BY month")
    if app.config["DATABASE_URL"] == "mysql":
        monthly = query("SELECT DATE_FORMAT(created_at,'%Y-%m') month,COUNT(*) total FROM leads GROUP BY month ORDER BY month")
    by_status = query("SELECT status label,COUNT(*) total FROM leads GROUP BY status")
    by_priority = query("SELECT priority label,COUNT(*) total FROM leads GROUP BY priority")
    total = query("SELECT COUNT(*) n FROM leads", one=True)["n"]
    converted = query("SELECT COUNT(*) n FROM leads WHERE status='Converted'", one=True)["n"]
    return jsonify(monthly=monthly, statuses=by_status, priorities=by_priority, conversion_rate=round(converted * 100 / total, 1) if total else 0)


@app.get("/api/leads")
@login_required
def api_leads():
    search = request.args.get("search", "").strip()
    priority, status = request.args.get("priority", ""), request.args.get("status", "")
    page, per_page = max(1, request.args.get("page", 1, type=int)), min(100, max(1, request.args.get("per_page", 20, type=int)))
    where, args = [], []
    if search:
        where.append("(name LIKE %s OR email LIKE %s OR company LIKE %s OR service_required LIKE %s)"); args.extend([f"%{search}%"] * 4)
    if priority in PRIORITIES: where.append("priority=%s"); args.append(priority)
    if status in STATUSES: where.append("status=%s"); args.append(status)
    clause = " WHERE " + " AND ".join(where) if where else ""
    total = query("SELECT COUNT(*) n FROM leads" + clause, args, one=True)["n"]
    sort = request.args.get("sort", "created_at")
    sort = sort if sort in {"created_at", "name", "priority", "status", "follow_up_date"} else "created_at"
    direction = "ASC" if request.args.get("direction") == "asc" else "DESC"
    rows = query(f"SELECT * FROM leads{clause} ORDER BY {sort} {direction} LIMIT %s OFFSET %s", (*args, per_page, (page - 1) * per_page))
    return jsonify(items=rows, total=total, page=page, pages=(total + per_page - 1) // per_page)


@app.route("/api/leads", methods=["POST"])
@login_required
def create_lead():
    data = request.get_json(silent=True) or request.form
    try: values = lead_payload(data)
    except ValueError as exc: return jsonify(error=str(exc)), 400
    lead_id = query("INSERT INTO leads(name,email,phone,company,service_required,message,priority,status,assigned_to,follow_up_date) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", values)
    record_activity("Lead created", f"Lead added for {values[0]}", lead_id)
    try: send_outgoing("lead.created", {"id": lead_id, "name": values[0], "email": values[1], "company": values[3], "service_required": values[4]})
    except Exception as exc: app.logger.warning("Outgoing webhook failed: %s", exc)
    return jsonify(id=lead_id), 201


@app.route("/api/leads/<int:lead_id>", methods=["GET", "PUT", "DELETE"])
@login_required
def lead_detail(lead_id):
    lead = query("SELECT * FROM leads WHERE id=%s", (lead_id,), one=True)
    if not lead: return jsonify(error="Lead not found"), 404
    if request.method == "GET":
        lead["analysis"] = query("SELECT * FROM ai_analysis WHERE lead_id=%s ORDER BY analyzed_at DESC LIMIT 1", (lead_id,), one=True)
        return jsonify(lead)
    if request.method == "DELETE":
        query("DELETE FROM leads WHERE id=%s", (lead_id,)); return jsonify(ok=True)
    data = request.get_json(silent=True) or {}
    merged = {**lead, **data}
    try: values = lead_payload(merged)
    except ValueError as exc: return jsonify(error=str(exc)), 400
    query("UPDATE leads SET name=%s,email=%s,phone=%s,company=%s,service_required=%s,message=%s,priority=%s,status=%s,assigned_to=%s,follow_up_date=%s WHERE id=%s", (*values, lead_id))
    record_activity("Lead updated", f"Lead updated for {values[0]}", lead_id)
    try: send_outgoing("lead.updated", {"id": lead_id, "name": values[0], "email": values[1], "priority": values[6], "status": values[7]})
    except Exception as exc: app.logger.warning("Outgoing webhook failed: %s", exc)
    return jsonify(ok=True)


@app.post("/api/leads/<int:lead_id>/analyze")
@login_required
def analyze_route(lead_id):
    lead = query("SELECT * FROM leads WHERE id=%s", (lead_id,), one=True)
    if not lead: return jsonify(error="Lead not found"), 404
    try: data = analyze_lead(lead)
    except Exception as exc: return jsonify(error=str(exc)), 502
    query("INSERT INTO ai_analysis(lead_id,summary,requirements,priority,reasoning,suggested_actions,generated_email,followup_message) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)", (lead_id, data["summary"], json.dumps(data["requirements"]), data["priority"], data["reasoning"], json.dumps(data["suggested_actions"]), data["generated_email"], data["followup_message"]))
    query("UPDATE leads SET priority=%s WHERE id=%s", (data["priority"], lead_id))
    record_activity("AI analysis", f"AI analyzed {lead['name']} as {data['priority']}", lead_id)
    return jsonify(data)


@app.route("/api/followups", methods=["GET", "POST"])
@login_required
def followups_api():
    if request.method == "GET":
        rows = query("SELECT f.*,l.name,l.email,l.company FROM followups f JOIN leads l ON l.id=f.lead_id ORDER BY f.due_date")
        return jsonify(rows)
    data = request.get_json(silent=True) or {}
    due = data.get("due_date", "")
    try: datetime.strptime(due, "%Y-%m-%d")
    except ValueError: return jsonify(error="A valid follow-up date is required."), 400
    lead_id = data.get("lead_id")
    if not query("SELECT id FROM leads WHERE id=%s", (lead_id,), one=True): return jsonify(error="Lead not found"), 404
    duplicate = query("SELECT id FROM followups WHERE lead_id=%s AND due_date=%s AND status='Upcoming'", (lead_id, due), one=True)
    if duplicate: return jsonify(error="An upcoming follow-up already exists for this lead and date."), 409
    fid = query("INSERT INTO followups(lead_id,due_date,notes) VALUES(%s,%s,%s)", (lead_id, due, data.get("notes", "")))
    record_activity("Follow-up scheduled", f"Follow-up scheduled for {due}", lead_id)
    return jsonify(id=fid), 201


@app.patch("/api/followups/<int:fid>")
@login_required
def update_followup(fid):
    item = query("SELECT * FROM followups WHERE id=%s", (fid,), one=True)
    if not item: return jsonify(error="Follow-up not found"), 404
    data = request.get_json(silent=True) or {}
    status = data.get("status", item["status"])
    if status not in {"Upcoming", "Completed", "Cancelled"}: return jsonify(error="Invalid follow-up status"), 400
    due = data.get("due_date", item["due_date"])
    try: datetime.strptime(due[:10], "%Y-%m-%d")
    except ValueError: return jsonify(error="Invalid follow-up date"), 400
    query("UPDATE followups SET due_date=%s,notes=%s,status=%s,completed_at=%s WHERE id=%s", (due, data.get("notes", item["notes"]), status, datetime.utcnow().isoformat() if status == "Completed" else None, fid))
    if status == "Completed":
        record_activity("Follow-up completed", "A follow-up was completed", item["lead_id"])
        try: send_outgoing("followup.completed", {"id": fid, "lead_id": item["lead_id"], "completed_at": datetime.utcnow().isoformat()})
        except Exception as exc: app.logger.warning("Outgoing webhook failed: %s", exc)
    return jsonify(ok=True)


@app.post("/api/emails/preview")
@login_required
def email_preview():
    lead_id = (request.get_json(silent=True) or {}).get("lead_id")
    lead = query("SELECT * FROM leads WHERE id=%s", (lead_id,), one=True)
    if not lead: return jsonify(error="Lead not found"), 404
    analysis = query("SELECT generated_email FROM ai_analysis WHERE lead_id=%s ORDER BY analyzed_at DESC LIMIT 1", (lead_id,), one=True)
    if not analysis:
        try: result = analyze_lead(lead); body = result["generated_email"]
        except Exception as exc: return jsonify(error=str(exc)), 502
    else: body = analysis["generated_email"]
    subject = f"Following up on your {lead['service_required'] or 'business'} enquiry"
    eid = query("INSERT INTO email_logs(lead_id,recipient,subject,body,status) VALUES(%s,%s,%s,%s,'Draft')", (lead_id, lead["email"], subject, body))
    return jsonify(id=eid, recipient=lead["email"], subject=subject, body=body)


@app.post("/api/emails/<int:eid>/send")
@login_required
def email_send(eid):
    item = query("SELECT * FROM email_logs WHERE id=%s", (eid,), one=True)
    if not item: return jsonify(error="Email draft not found"), 404
    if item["status"] == "Sent": return jsonify(error="This email has already been sent."), 409
    reviewed = request.get_json(silent=True) or {}
    subject = str(reviewed.get("subject", item["subject"])).strip()
    body = str(reviewed.get("body", item["body"])).strip()
    if not subject or not body: return jsonify(error="Subject and message are required."), 400
    query("UPDATE email_logs SET subject=%s,body=%s WHERE id=%s", (subject, body, eid))
    try: provider_id = send_gmail(item["recipient"], subject, body)
    except Exception as exc:
        query("UPDATE email_logs SET status='Failed' WHERE id=%s", (eid,)); return jsonify(error=f"Gmail send failed: {exc}"), 502
    query("UPDATE email_logs SET status='Sent',provider_id=%s,sent_at=%s WHERE id=%s", (provider_id, datetime.utcnow().isoformat(), eid))
    record_activity("Email sent", f"Email sent to {item['recipient']}", item["lead_id"])
    return jsonify(ok=True, provider_id=provider_id)


def webhook_auth():
    expected = app.config["WEBHOOK_SECRET"]
    supplied = request.headers.get("X-Webhook-Secret", "")
    return bool(expected and hmac.compare_digest(expected, supplied))


def webhook_endpoint(kind):
    if not webhook_auth(): return jsonify(error="Unauthorized"), 401
    data = request.get_json(silent=True) or {}
    if kind == "lead-updated":
        lead_id = data.get("lead_id")
        if not lead_id or not query("SELECT id FROM leads WHERE id=%s", (lead_id,), one=True): return jsonify(error="Valid lead_id required"), 400
        record_activity("External update", data.get("note", "Lead update received from integration"), lead_id)
        if data.get("status") in STATUSES or data.get("priority") in PRIORITIES:
            query("UPDATE leads SET status=COALESCE(%s,status),priority=COALESCE(%s,priority) WHERE id=%s", (data.get("status") if data.get("status") in STATUSES else None, data.get("priority") if data.get("priority") in PRIORITIES else None, lead_id))
    elif kind == "followup-completed":
        fid = data.get("followup_id")
        if not fid or not query("SELECT id FROM followups WHERE id=%s", (fid,), one=True): return jsonify(error="Valid followup_id required"), 400
        query("UPDATE followups SET status='Completed',completed_at=%s WHERE id=%s", (datetime.utcnow().isoformat(), fid))
    else:
        eid = data.get("email_id")
        if not eid or not query("SELECT id FROM email_logs WHERE id=%s", (eid,), one=True): return jsonify(error="Valid email_id required"), 400
        status = data.get("status")
        if status not in {"Sent", "Delivered", "Bounced", "Failed"}: return jsonify(error="Invalid email status"), 400
        query("UPDATE email_logs SET status=%s WHERE id=%s", (status, eid))
    return jsonify(ok=True)


for event in ("lead-updated", "followup-completed", "email-status"):
    app.add_url_rule(f"/api/webhooks/n8n/{event}", f"webhook_{event}", lambda event=event: webhook_endpoint(event), methods=["POST"])


@app.errorhandler(404)
def not_found(_):
    if request.path.startswith("/api/"): return jsonify(error="Not found"), 404
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")
