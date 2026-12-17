import json
import re
import requests
from flask import current_app


def analyze_lead(lead):
    key = current_app.config["GROQ_API_KEY"]
    if not key:
        raise RuntimeError("Groq is not configured. Add GROQ_API_KEY to your environment.")
    prompt = f'''Analyze this business enquiry and return only valid JSON with keys: summary (string), requirements (array of strings), priority (Hot|Warm|Cold), reasoning (string), suggested_actions (array of strings), generated_email (string), followup_message (string). Be concise, specific and professional. Never invent facts.\nCustomer: {lead['name']}\nCompany: {lead.get('company') or 'Not provided'}\nService: {lead.get('service_required') or 'Not specified'}\nMessage: {lead.get('message') or ''}'''
    response = requests.post("https://api.groq.com/openai/v1/chat/completions", headers={"Authorization": f"Bearer {key}"}, json={"model": current_app.config["GROQ_MODEL"], "temperature": 0.3, "response_format": {"type": "json_object"}, "messages": [{"role": "system", "content": "You are a careful B2B sales assistant. Output valid JSON only."}, {"role": "user", "content": prompt}]}, timeout=40)
    response.raise_for_status()
    raw = response.json()["choices"][0]["message"]["content"]
    data = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.I).strip())
    required = {"summary", "requirements", "priority", "reasoning", "suggested_actions", "generated_email", "followup_message"}
    if not required.issubset(data) or data["priority"] not in {"Hot", "Warm", "Cold"} or not isinstance(data["requirements"], list) or not isinstance(data["suggested_actions"], list):
        raise ValueError("Groq returned an incomplete or invalid analysis.")
    return data
