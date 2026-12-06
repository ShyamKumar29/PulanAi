"""Question -> plan. A bilingual (Tamil / English / Tanglish) rule planner always runs; an optional
local LLM (OpenAI-compatible server on this machine, e.g. Ollama or llama.cpp) can propose the plan
instead, but its output is validated against the same tool catalogue and may only use numbers that
appear in the question. The planner never computes figures; tools do."""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request

INTENTS: list[tuple[str, list[str]]] = [   # priority order: the first intent with a keyword hit wins
    ("legal", ["section", "legal", "law ", "bns", "ipc", "it act", "சட்ட", "பிரிவு", "sattam", "pirivu"]),
    ("guilt", ["guilty", "culprit", "criminal", "accused", "arrest", "convict", "குற்றவாளி", "கைது",
               "kutravali", "kutravaali"]),
    ("owner", ["owner", "who owns", "subscriber", "caf", "whose number", "registered to", "belongs to", "name of",
               "உரிமையாளர்", "சந்தாதாரர்", "யாருடைய", "yaarudaya"]),
    ("what_next", ["what next", "next step", "what should", "what to do", "next action", "அடுத்து",
                   "அடுத்த நடவடிக்கை", "என்ன செய்ய", "adutha", "enna seiya", "enna pannanum"]),
    ("cross_case", ["other case", "another case", " cross", "linked case", "common", "other fir", "வேறு வழக்கு",
                    "பிற வழக்கு", "மற்ற வழக்கு", "பொதுவான", "vera case"]),
    ("before_payment", ["before payment", "before each payment", "before transfer", "before each transfer",
                        "before the transfer", "before paying", "just before", "முன் வந்த அழைப்பு",
                        "அனுப்பும் முன்", "அனுப்புவதற்கு முன்", "செலுத்தும் முன்", "செலுத்துவதற்கு முன்", "munnadi"]),
    ("pass_through", ["mule", "pass-through", "pass through", "rapid", "immediately", "quickly", "credit then debit",
                      "credit-then-debit", "in and out", "உடனே", "உடனடியாக", "விரைவாக", "udane", "udanae"]),
    ("round", [" round", "ரவுண்ட்", "முழுத் தொகை", "முழு தொகை", "முழு ஆயிர", "மடங்கு"]),
    ("forwarding", ["forward", "divert", "diversion", "திசைமாற்ற", "மாற்றி அனுப்ப"]),
    ("night", ["night", "midnight", "late hour", "இரவு", "நள்ளிரவு", "raathiri", "rathiri", "iravu"]),
    ("imei", ["imei", "handset", "device", "same phone", "ஒரே கைபேசி", "கருவி"]),
    ("spikes", ["spike", "unusual day", "peak", "busiest", "which day", "sudden", "திடீர்", "அதிகரிப்பு",
                "அசாதாரண", "எந்த நாள்", "வழக்கத்துக்கு மாறான"]),
    ("first_last", ["first", "last", "முதல்", "கடைசி", "modhal", "kadaisi"]),
    ("money_trail", ["money", "trail", "transfer", "fund", "flow", "where did", "paid", "rupees", "பணம்", "பணப்",
                     "பரிமாற்ற", "தொகை", "panam", "kaasu"]),
    ("top_contacts", ["top contact", " most", "frequent", "contacts", "talked", "spoke", "who called", "அதிகம்",
                      "அதிகமாக", "யாருடன்", "யாரிடம்", "தொடர்பு", "adhigam", "athigam", "kooda", "kitta",
                      "pesinanga", "pesinar"]),
    ("profile", ["profile", "summary", "details", "tell me about", "who is", "சுயவிவரம்", "விவரம்", "பற்றி",
                 "pathi", "patri"]),
]
NAMES = [i for i, _ in INTENTS]
TANGLISH = {"yaar", "yaaru", "enga", "enna", "panam", "pesinanga", "pesinar", "adhigam", "athigam", "iravu",
            "raathiri", "adutha", "pannanum", "seiyanum", "kitta", "kooda", "ponuchu", "vandhuchu", "evlo",
            "eppo", "sollu", "pathi", "kaasu", "udane", "munnadi", "kutravali", "irukka", "irukku"}
UNDERSTOOD = {
    "legal": ("Legal provisions (advisory, on request)", "சட்டப் பிரிவுகள் (ஆலோசனை மட்டும்)"),
    "guilt": ("A question about guilt", "குற்றம் பற்றிய கேள்வி"),
    "owner": ("Who owns a number", "எண்ணின் உரிமையாளர் யார்"),
    "what_next": ("Suggested next steps for this case", "இந்த வழக்கில் அடுத்த நடவடிக்கைகள்"),
    "cross_case": ("Identifiers shared with other cases", "பிற வழக்குகளுடன் பொதுவான அடையாளங்கள்"),
    "before_payment": ("Calls that came just before payments", "பணம் அனுப்பும் முன் வந்த அழைப்புகள்"),
    "pass_through": ("Money that came in and went out fast", "வந்த உடனே வெளியேறிய பணம்"),
    "round": ("Round-figure transactions", "முழு ஆயிரங்களில் உள்ள பரிவர்த்தனைகள்"),
    "forwarding": ("Call forwarding", "அழைப்பு மாற்றி அனுப்புதல்"),
    "night": ("Calls in a night-time window", "இரவு நேர அழைப்புகள்"),
    "imei": ("Handsets (IMEI) and the SIMs used in them", "கைபேசி (IMEI) மற்றும் அதில் பயன்பட்ட SIM கள்"),
    "spikes": ("Days with unusual activity", "வழக்கத்துக்கு மாறான செயல்பாடு உள்ள நாட்கள்"),
    "first_last": ("First and last contact", "முதல் மற்றும் கடைசி தொடர்பு"),
    "money_trail": ("Follow the money between accounts", "கணக்குகளுக்கு இடையே பணப் பாதை"),
    "top_contacts": ("Most frequent contacts of a number", "ஒரு எண்ணின் அதிகத் தொடர்புகள்"),
    "profile": ("Profile of a number", "ஒரு எண்ணின் விவரம்"),
    "unknown": ("No matching question type", "பொருந்தும் கேள்வி வகை இல்லை"),
}


def language(q: str) -> str:
    tamil = sum(1 for ch in q if "஀" <= ch <= "௿")
    latin_words = re.findall(r"[a-zA-Z]{2,}", q)
    if tamil:
        return "mixed" if len(latin_words) >= 2 else "ta"
    return "mixed" if any(w.lower() in TANGLISH for w in latin_words) else "en"


def entities(q: str) -> dict:
    nums = re.findall(r"(?<!\d)\d{9,18}(?!\d)", q)
    phones = [n for n in nums if len(n) == 10 and n[0] in "6789"]
    imeis = [n for n in nums if len(n) == 15]
    accounts = [n for n in nums if n not in phones and n not in imeis]
    hours = None
    m = re.search(r"(?<!\d)(\d{1,2})\s*(?:am|a\.m\.|மணி)?\s*(?:-|–|to|முதல்|and|&)\s*(\d{1,2})(?!\d)", q, re.I)
    if m and 0 <= int(m.group(1)) < int(m.group(2)) <= 24:
        hours = [int(m.group(1)), int(m.group(2))]
    return {"phones": phones, "accounts": accounts, "imeis": imeis, "hours": hours}


def rule_plan(q: str, ctx: dict) -> dict:
    low = " " + q.lower() + " "
    ents = entities(q)
    intent, matched = None, None
    for name, words in INTENTS:
        hit = next((w for w in words if w in low), None)
        if name == "night" and not hit and re.search(r"\b\d{1,2}\s*(am|a\.m\.)\b", low):
            hit = "am"
        if hit:
            intent, matched = name, hit
            break
    has_entity = any(ents[k] for k in ("phones", "accounts", "imeis"))
    followup = False
    if intent is None and has_entity and ctx.get("intent") not in (None, "unknown", "what_next", "cross_case", "guilt", "legal"):
        intent, matched, followup = ctx["intent"], "follow-up", True
    elif intent is None and has_entity:
        intent, matched = "profile", "number only"
    elif intent is None:
        intent = "unknown"
    if not has_entity and ctx.get("number") and intent in ("night", "top_contacts", "profile", "first_last",
                                                            "spikes", "imei", "owner"):
        ents["phones"] = [ctx["number"]]
        followup = True
    return {"intent": intent, "matched": matched, "followup": followup, "entities": ents, "planner": "rules"}


SYSTEM = ("You route police investigators' questions about one case to analysis tools. Reply with JSON only: "
          '{"intent": one of ' + json.dumps(NAMES + ["unknown"]) + ', "phones": [...], "accounts": [...], '
          '"imeis": [...], "hours": [start, end] or null}. Copy numbers exactly from the question; never invent '
          "one. Questions may be in Tamil, English or Tamil written in English letters.")


def llm_plan(q: str) -> dict | None:
    url = os.environ.get("PULANAI_LLM_URL", "").rstrip("/")
    if not url or urllib.parse.urlparse(url).hostname not in ("127.0.0.1", "localhost", "::1"):
        return None                            # offline guarantee: only a model served on this machine
    body = {"model": os.environ.get("PULANAI_LLM_MODEL", "qwen2.5:7b-instruct"), "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": q}]}
    req = urllib.request.Request(url + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            out = json.loads(json.load(r)["choices"][0]["message"]["content"])
    except Exception:
        return None
    if out.get("intent") not in NAMES:
        return None
    ents = entities(q)
    for k in ("phones", "accounts", "imeis"):
        vals = [str(v) for v in out.get(k) or []]
        if any(v not in q for v in vals):      # a number not in the question: reject the whole plan
            return None
        ents[k] = vals or ents[k]
    return {"intent": out["intent"], "matched": "local model", "followup": False, "entities": ents, "planner": "local-llm"}


def plan(q: str, ctx: dict) -> dict:
    p = llm_plan(q) or rule_plan(q, ctx)
    p["lang"] = language(q)
    en, ta = UNDERSTOOD[p["intent"]]
    p["understood"] = {"en": en, "ta": ta}
    return p
