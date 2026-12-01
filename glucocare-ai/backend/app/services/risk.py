"""Organ risk estimates from recorded laboratory values.

Kidney: KFRE 4-variable (Tangri 2011/2016). Heart: Framingham 2008 general CVD (D'Agostino). Liver: FIB-4 and Hepatic
Steatosis Index. These are PUBLISHED, validated equations, not models trained here (the supplied datasets contain no
outcome labels). All three are linear in their inputs (after log transforms), so the exact SHAP value of each input is
its coefficient times its distance from the reference value: that is what the explanation charts show.
When a model cannot run (missing inputs) the transparent rule-based screening below is used instead.
Each result lists the report values that produced it, the source report date and the date it was calculated.
It is decision-support information for the doctor and not a diagnosis.
"""
from __future__ import annotations

from datetime import date
from math import exp, log, sqrt

LEVEL_LABEL = {"low": "Low Risk", "moderate": "Moderate Risk", "high": "High Risk", "insufficient": "Insufficient Data"}
METHOD = "Published risk equations (KFRE, Framingham 2008, FIB-4 / HSI) with rule-based screening when inputs are missing"
DISCLAIMER = "Decision-support information for the doctor. Not a medical diagnosis."

HEART_KEYS = ("total_cholesterol", "ldl", "hdl", "triglycerides")
LIVER_KEYS = ("sgot", "sgpt", "ggtp")


def _row_with(labs: list[dict], keys) -> dict | None:
    """Most recent lab row that has at least one of the keys (values are taken from that single report)."""
    for r in sorted(labs, key=lambda r: r["collected_on"], reverse=True):
        if any(r.get(k) is not None for k in keys):
            return r
    return None


def _param(key, label, value, status, reference, unit="mg/dL"):
    return {"key": key, "label": label, "value": value, "unit": unit, "status": status, "reference": reference}


def heart_rule(labs: list[dict], sex: str | None) -> dict:
    row = _row_with(labs, HEART_KEYS)
    out = {"level": "insufficient", "source_date": None, "parameters": [], "message": None}
    if not row:
        out["message"] = "Insufficient data for heart risk screening: no cholesterol, LDL, HDL or triglyceride values."
        return out
    params, n_high, score = [], 0, 0

    def tiered(key, label, b, h, ref):
        nonlocal n_high, score
        v = row.get(key)
        if v is None:
            return
        st = "high" if v >= h else "borderline" if v >= b else "normal"
        n_high += st == "high"
        score += {"high": 2, "borderline": 1, "normal": 0}[st]
        params.append(_param(key, label, v, st, ref))

    tiered("total_cholesterol", "Total cholesterol", 200, 240, "< 200")
    tiered("ldl", "LDL cholesterol", 100, 160, "< 100")
    tiered("triglycerides", "Triglycerides", 150, 200, "< 150")
    v = row.get("hdl")
    if v is not None:
        cut = 50 if sex == "F" else 40
        st = "low" if v < cut else "normal"
        score += st == "low"
        params.append(_param("hdl", "HDL cholesterol", v, st, f"> {cut}"))
    out["source_date"] = row["collected_on"].isoformat()[:10]
    out["parameters"] = params
    if len(params) < 2:
        out["message"] = "Insufficient data for heart risk screening: at least two lipid values are needed."
        return out
    ldl, tg = row.get("ldl"), row.get("triglycerides")
    if n_high >= 2 or (ldl is not None and ldl >= 190) or (tg is not None and tg >= 500):
        out["level"] = "high"
    elif n_high >= 1 or score >= 2 or any(q["key"] == "hdl" and q["status"] == "low" for q in params):
        out["level"] = "moderate"
    else:
        out["level"] = "low"
    return out


def liver_rule(labs: list[dict]) -> dict:
    row = _row_with(labs, LIVER_KEYS)
    out = {"level": "insufficient", "source_date": None, "parameters": [], "message": None}
    if not row or (row.get("sgot") is None and row.get("sgpt") is None):
        out["message"] = "Insufficient data for liver risk screening: SGOT or SGPT is not available."
        return out
    uln = {"sgot": 40.0, "sgpt": 40.0, "ggtp": 55.0}
    label = {"sgot": "SGOT (AST)", "sgpt": "SGPT (ALT)", "ggtp": "GGTP"}
    params, ratios = [], []
    for k in LIVER_KEYS:
        v = row.get(k)
        if v is None:
            continue
        ratio = v / uln[k]
        ratios.append(ratio)
        st = "high" if ratio > 3 else "borderline" if ratio > 1 else "normal"
        params.append(_param(k, label[k], v, st, f"≤ {int(uln[k])}", "U/L"))
    out["parameters"] = params
    out["source_date"] = row["collected_on"].isoformat()[:10]
    if any(r > 3 for r in ratios) or sum(r > 2 for r in ratios) >= 2:
        out["level"] = "high"
    elif any(r > 1 for r in ratios):
        out["level"] = "moderate"
    else:
        out["level"] = "low"
    return out


def _latest(labs: list[dict], key: str):
    row = _row_with(labs, (key,))
    return (row[key], row["collected_on"]) if row else (None, None)


def kidney_rule(labs: list[dict], sex: str | None = None) -> dict:
    """Needs eGFR, urine albumin (ACR) or creatinine. Uric acid alone is never used to assess the kidney."""
    out = {"level": "insufficient", "source_date": None, "parameters": [], "message": None}
    egfr, d1 = _latest(labs, "egfr")
    acr, d2 = _latest(labs, "urine_acr")
    cr, d3 = _latest(labs, "creatinine")
    params, levels, dates = [], [], []

    def add(key, label, v, unit, ref, status, level, d):
        params.append(_param(key, label, v, status, ref, unit))
        levels.append(level)
        dates.append(d)

    if egfr is not None:
        lv = "high" if egfr < 30 else "moderate" if egfr < 60 else "low"
        add("egfr", "eGFR", egfr, "mL/min/1.73m²", "≥ 60", {"high": "high", "moderate": "borderline", "low": "normal"}[lv], lv, d1)
    if acr is not None:
        lv = "high" if acr >= 300 else "moderate" if acr >= 30 else "low"
        add("urine_acr", "Urine albumin/creatinine", acr, "mg/g", "< 30", {"high": "high", "moderate": "borderline", "low": "normal"}[lv], lv, d2)
    if cr is not None:
        uln = 1.1 if sex == "F" else 1.3
        lv = "high" if cr >= 2.0 else "moderate" if cr > uln else "low"
        if egfr is None:  # creatinine is used on its own only when eGFR is missing
            add("creatinine", "Creatinine", cr, "mg/dL", f"≤ {uln}", {"high": "high", "moderate": "borderline", "low": "normal"}[lv], lv, d3)
        else:
            params.append(_param("creatinine", "Creatinine", cr, "info", f"≤ {uln}", "mg/dL"))
    ua, d4 = _latest(labs, "uric_acid")
    if not levels:
        out["message"] = "Insufficient data for kidney risk assessment: creatinine, eGFR and urine albumin are not in the reports."
        if ua is not None:
            out["parameters"] = [_param("uric_acid", "Uric acid (recorded, not sufficient alone)", ua, "info", "", "mg/dL")]
            out["source_date"] = d4.isoformat()[:10]
        return out
    out["parameters"] = params
    out["source_date"] = max(dates).isoformat()[:10]
    out["level"] = "high" if "high" in levels else "moderate" if "moderate" in levels else "low"
    return out


# ---------------------------------------------------------------- published equations
KFRE_S0 = {2: 0.9750, 5: 0.9240}  # baseline survival, North American cohort calibration
FRAM = {  # D'Agostino 2008 general CVD, 10-year
    "M": dict(age=3.06117, tc=1.12370, hdl=-0.93263, sbp_u=1.93303, sbp_t=1.99881, smoker=0.65451, dm=0.57367, const=-23.9802, s0=0.88936),
    "F": dict(age=2.32888, tc=1.20904, hdl=-0.70833, sbp_u=2.76157, sbp_t=2.82263, smoker=0.52873, dm=0.69154, const=-26.1931, s0=0.95012),
}
FRAM_REF = dict(age=50, tc=180, hdl=55, sbp=115)  # reference adult for the explanation chart


def ckd_epi_2021(creatinine: float, age: float, sex: str) -> float:
    k, a = (0.7, -0.241) if sex == "F" else (0.9, -0.302)
    r = creatinine / k
    return round(142 * min(r, 1) ** a * max(r, 1) ** -1.2 * 0.9938 ** age * (1.012 if sex == "F" else 1), 1)


def kfre(age: float, sex: str, egfr: float, acr: float) -> dict:
    parts = {
        "age": -0.2201 * (age / 10 - 7.036),
        "sex": 0.2467 * ((1 if sex == "M" else 0) - 0.5642),
        "egfr": -0.5567 * (egfr / 5 - 7.222),
        "acr": 0.4510 * (log(max(acr, 1.0)) - 5.137),
    }
    lp = sum(parts.values())
    return {"risk": {y: round(100 * (1 - s0 ** exp(lp)), 1) for y, s0 in KFRE_S0.items()}, "parts": parts}


def framingham(sex: str, age: float, tc: float, hdl: float, sbp: float, treated: bool, smoker: bool, diabetes: bool) -> dict:
    c = FRAM[sex]
    sb = c["sbp_t"] if treated else c["sbp_u"]
    parts = {"age": c["age"] * (log(age) - log(FRAM_REF["age"])), "tc": c["tc"] * (log(tc) - log(FRAM_REF["tc"])),
             "hdl": c["hdl"] * (log(hdl) - log(FRAM_REF["hdl"])), "sbp": sb * log(sbp) - c["sbp_u"] * log(FRAM_REF["sbp"]),
             "smoker": c["smoker"] * smoker, "dm": c["dm"] * diabetes}
    lp = c["age"] * log(age) + c["tc"] * log(tc) + c["hdl"] * log(hdl) + sb * log(sbp) + c["smoker"] * smoker + c["dm"] * diabetes + c["const"]
    base_lp = (c["age"] * log(FRAM_REF["age"]) + c["tc"] * log(FRAM_REF["tc"]) + c["hdl"] * log(FRAM_REF["hdl"])
               + c["sbp_u"] * log(FRAM_REF["sbp"]) + c["const"])
    return {"risk": round(100 * (1 - c["s0"] ** exp(lp)), 1), "reference_risk": round(100 * (1 - c["s0"] ** exp(base_lp)), 1), "parts": parts}


def fib4(age: float, ast: float, alt: float, plt: float) -> dict:
    v = age * ast / (plt * sqrt(alt))
    parts = {"age": log(age / 40), "ast": log(ast / 25), "platelets": -log(plt / 250), "alt": -0.5 * log(alt / 25)}
    return {"score": round(v, 2), "parts": parts}


def hsi(alt: float, ast: float, bmi: float, diabetes: bool, sex: str) -> dict:
    parts = {"alt_ast": 8 * (alt / ast - 1), "bmi": bmi - 22, "diabetes": 2.0 * diabetes, "sex": 2.0 if sex == "F" else 0.0}
    return {"score": round(8 * alt / ast + bmi + 2 * diabetes + (2 if sex == "F" else 0), 1), "parts": parts}


def _items(parts: dict, labels: dict, shown: dict) -> list[dict]:
    out = [{"key": k, "label": labels[k], "value": shown.get(k), "effect": round(v, 3)} for k, v in parts.items()]
    return sorted(out, key=lambda x: -abs(x["effect"]))


def _blank(msg=None):
    return {"level": "insufficient", "source_date": None, "parameters": [], "message": msg, "model": None,
            "probabilities": [], "scores": [], "explain": []}


def _diabetic(labs) -> bool:
    a, b, c = _latest(labs, "hba1c")[0], _latest(labs, "fbs")[0], _latest(labs, "ppbs")[0]
    return bool((a is not None and a >= 6.5) or (b is not None and b >= 126) or (c is not None and c >= 200))


def _num(v, unit):
    return f"{v:g} {unit}"


def kidney(labs, sex=None, age=None, vitals=None) -> dict:
    base = kidney_rule(labs, sex)
    base.update(model=None, probabilities=[], scores=[], explain=[])
    egfr, d_e = _latest(labs, "egfr")
    acr, d_a = _latest(labs, "urine_acr")
    cr, d_c = _latest(labs, "creatinine")
    note = None
    if egfr is None and cr is not None and age and sex in ("M", "F"):
        egfr, d_e = ckd_epi_2021(cr, age, sex), d_c
        note = f"eGFR {egfr} calculated from creatinine (CKD-EPI 2021)."
        base["parameters"].append(_param("egfr_calc", "eGFR (calculated)", egfr, "info", "≥ 60", "mL/min/1.73m²"))
        if base["level"] in ("insufficient", "low", "moderate") and egfr < 60:
            base["level"] = "moderate" if egfr >= 30 else "high"
            base["message"] = None
            base["source_date"] = d_c.isoformat()[:10]
    if egfr is None or acr is None or not age or sex not in ("M", "F"):
        if egfr is not None and egfr < 60 and acr is None:
            base["message"] = "Urine albumin/creatinine ratio (ACR) is needed to calculate the 2- and 5-year kidney failure probability."
        return base
    if egfr >= 60:
        base["message"] = "eGFR is 60 or above. The kidney failure equation is validated only for eGFR below 60, so no probability is shown."
        return base
    r = kfre(age, sex, egfr, acr)
    p5 = r["risk"][5]
    base.update(level="high" if p5 >= 10 else "moderate" if p5 >= 3 else "low", message=note, model="KFRE 4-variable (Tangri et al.)",
                probabilities=[{"label": "2-year", "value": r["risk"][2]}, {"label": "5-year", "value": r["risk"][5]}],
                source_date=max(d_e, d_a).isoformat()[:10])
    base["scores"] = []
    labels = {"age": "Age", "sex": "Sex", "egfr": "eGFR", "acr": "Urine ACR"}
    shown = {"age": f"{age:g} y", "sex": "Male" if sex == "M" else "Female", "egfr": _num(egfr, "mL/min"), "acr": _num(acr, "mg/g")}
    base["explain"] = [{"title": "What moved the 5-year kidney failure risk", "unit": "log-risk", "items": _items(r["parts"], labels, shown),
                        "note": "Relative to the average patient the equation was built on. Bars to the right raise risk, to the left lower it."}]
    if vitals and vitals.get("systolic"):
        base["parameters"].append(_param("sbp", "Blood pressure (context only)", f'{vitals["systolic"]}/{vitals["diastolic"]}', "info", "< 130/80", "mmHg"))
    h, _ = _latest(labs, "hba1c")
    if h is not None:
        base["parameters"].append(_param("hba1c", "HbA1c (context only)", h, "info", "< 7", "%"))
    return base


def heart(labs, sex=None, age=None, vitals=None) -> dict:
    base = heart_rule(labs, sex)
    base.update(model=None, probabilities=[], scores=[], explain=[])
    tc, d1 = _latest(labs, "total_cholesterol")
    hd, d2 = _latest(labs, "hdl")
    if tc is None or hd is None or not age or sex not in ("M", "F"):
        return base
    if not vitals or not vitals.get("systolic"):
        base["message"] = (base["message"] + " " if base["message"] else "") + "Add blood pressure to get the 10-year cardiovascular risk."
        return base
    if not 30 <= age <= 74:
        base["message"] = "The 10-year score is validated for ages 30 to 74. Lipid-based screening is shown instead."
        return base
    dm = _diabetic(labs)
    r = framingham(sex, age, tc, hd, vitals["systolic"], bool(vitals.get("on_bp_treatment")), bool(vitals.get("smoker")), dm)
    risk10 = r["risk"]
    labels = {"age": "Age", "tc": "Total cholesterol", "hdl": "HDL cholesterol", "sbp": "Systolic BP", "smoker": "Smoking", "dm": "Diabetes"}
    shown = {"age": f"{age:g} y", "tc": _num(tc, "mg/dL"), "hdl": _num(hd, "mg/dL"), "sbp": f'{vitals["systolic"]} mmHg',
             "smoker": "Yes" if vitals.get("smoker") else "No", "dm": "Yes" if dm else "No"}
    base.update(level="high" if risk10 >= 20 else "moderate" if risk10 >= 10 else "low", message=None,
                model="Framingham 2008 general cardiovascular risk", probabilities=[{"label": "10-year", "value": risk10}],
                source_date=max(d1, d2).isoformat()[:10])
    base["explain"] = [{"title": "What moved the 10-year heart risk", "unit": "log-risk", "items": _items(r["parts"], labels, shown),
                        "note": f"Compared with a {FRAM_REF['age']}-year-old of the same sex with cholesterol {FRAM_REF['tc']}, HDL {FRAM_REF['hdl']}, "
                                f"BP {FRAM_REF['sbp']}, non-smoking, no diabetes (their 10-year risk: {r['reference_risk']}%)."}]
    base["parameters"].append(_param("bp", "Blood pressure", f'{vitals["systolic"]}/{vitals["diastolic"]}', "info", "< 130/80", "mmHg"))
    h, _ = _latest(labs, "hba1c")
    if h is not None:
        base["parameters"].append(_param("hba1c", "HbA1c (context only)", h, "info", "< 7", "%"))
    return base


def liver(labs, sex=None, age=None, bmi=None) -> dict:
    base = liver_rule(labs)
    base.update(model=None, probabilities=[], scores=[], explain=[])
    ast, d1 = _latest(labs, "sgot")
    alt, d2 = _latest(labs, "sgpt")
    plt, d3 = _latest(labs, "platelets")
    if ast is None or alt is None:
        return base
    dates, levels, explain = [d1, d2], [], []
    dm = _diabetic(labs)
    if plt is not None and age:
        f = fib4(age, ast, alt, plt)
        hi, lo = (2.67, 1.3) if age < 65 else (2.67, 2.0)
        band = "High" if f["score"] > hi else "Indeterminate" if f["score"] >= lo else "Low"
        base["scores"].append({"label": "FIB-4 (fibrosis)", "value": f["score"], "band": band + " likelihood of advanced fibrosis"})
        levels.append("high" if band == "High" else "moderate" if band == "Indeterminate" else "low")
        dates.append(d3)
        labels = {"age": "Age", "ast": "AST (SGOT)", "platelets": "Platelets", "alt": "ALT (SGPT)"}
        shown = {"age": f"{age:g} y", "ast": _num(ast, "U/L"), "platelets": _num(plt, "×10³/µL"), "alt": _num(alt, "U/L")}
        explain.append({"title": "What moved the fibrosis score (FIB-4)", "unit": "log-risk", "items": _items(f["parts"], labels, shown),
                        "note": "Compared with age 40, AST 25, ALT 25, platelets 250. FIB-4 is a product of these, so effects are shown on a log scale."})
        base["parameters"].append(_param("platelets", "Platelets", plt, "info", "150 – 450", "×10³/µL"))
    if bmi and sex in ("M", "F"):
        h = hsi(alt, ast, bmi, dm, sex)
        band = "Fatty liver likely" if h["score"] > 36 else "Fatty liver unlikely" if h["score"] < 30 else "Indeterminate"
        base["scores"].append({"label": "Hepatic Steatosis Index", "value": h["score"], "band": band})
        levels.append("moderate" if h["score"] > 36 else "low")
        labels = {"alt_ast": "ALT / AST ratio", "bmi": "BMI", "diabetes": "Diabetes", "sex": "Female sex"}
        shown = {"alt_ast": f"{alt / ast:.2f}", "bmi": f"{bmi:g}", "diabetes": "Yes" if dm else "No", "sex": "Yes" if sex == "F" else "No"}
        explain.append({"title": "What moved the fatty-liver score (HSI)", "unit": "points", "items": _items(h["parts"], labels, shown),
                        "note": "Compared with ALT = AST, BMI 22, no diabetes, male. HSI above 36 suggests fatty liver."})
    if not levels:
        base["message"] = (base["message"] + " " if base["message"] else "") + "Platelets (for FIB-4) or BMI (for the fatty-liver index) are needed for liver scores."
        return base
    base.update(level="high" if "high" in levels else "moderate" if "moderate" in levels else "low", message=None,
                model="FIB-4 and Hepatic Steatosis Index", explain=explain, source_date=max(dates).isoformat()[:10])
    return base


def assess(labs: list[dict], sex: str | None, today: date | None = None, age: int | None = None,
           bmi: float | None = None, vitals: dict | None = None) -> dict:
    res = {"kidney": kidney(labs, sex, age, vitals), "heart": heart(labs, sex, age, vitals), "liver": liver(labs, sex, age, bmi)}
    for v in res.values():
        v["label"] = LEVEL_LABEL[v["level"]]
    return {"method": METHOD, "disclaimer": DISCLAIMER, "prediction_date": (today or date.today()).isoformat(), **res}
