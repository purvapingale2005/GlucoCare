"""Unit tests for the pure (database-free) logic: alerts, organ risk screening, security, dataset cleaning."""
import os
from datetime import date, datetime

os.environ.setdefault("SECRET_KEY", "x" * 40)

import pandas as pd  # noqa: E402

from app.auth import security  # noqa: E402
from app.services import dataset_cleaning as dc, reference, risk  # noqa: E402
calc_bmi = reference.calc_bmi


def L(d, **kw):
    return {"collected_on": date.fromisoformat(d), **kw}


def test_password_hash_roundtrip():
    h = security.hash_password("Secret123")
    assert security.verify_password("Secret123", h)
    assert not security.verify_password("wrong", h)
    assert security.password_problem("short") and security.password_problem("onlyletters") is not None
    assert security.password_problem("Abcdefg1") is None


def test_jwt_roundtrip():
    p = security.decode_token(security.create_access_token(5, "doctor"))
    assert p["sub"] == "5" and p["role"] == "doctor"


def test_bmi_calculation():
    assert calc_bmi(170, 70) == 24.2
    assert calc_bmi(None, 70) is None


def test_alert_uses_latest_value_only():
    labs = [L("2024-01-01", hba1c=9.5, fbs=200), L("2025-01-01", hba1c=5.6, fbs=95)]
    assert reference.compute_alerts(labs, []) == []


def test_alert_hba1c_and_ppbs():
    a = reference.compute_alerts([L("2025-01-01", hba1c=9.4, ppbs=210)], [])
    keys = {x["rule_key"]: x["severity"] for x in a}
    assert keys["hba1c_marked_high"] == "high" and keys["ppbs_high"] == "moderate"


def test_critical_home_reading():
    now = datetime.now()
    a = reference.compute_alerts([], [{"measured_at": now, "value_mg_dl": 48, "context": "fasting"}], today=now.date())
    assert a and a[0]["severity"] == "critical"


def test_lab_flags_sex_specific():
    assert reference.lab_flag("hdl", 45, "F") == "L"
    assert reference.lab_flag("hdl", 45, "M") is None
    assert reference.lab_flag("ldl", 130, "M") == "H"


# ------------------------------------------------------------------ organ risk screening
def test_kidney_levels_with_markers():
    assert risk.assess([L("2025-01-01", egfr=95, urine_acr=10)], "M")["kidney"]["level"] == "low"
    assert risk.assess([L("2025-01-01", egfr=55)], "M")["kidney"]["level"] == "moderate"
    assert risk.assess([L("2025-01-01", egfr=80, urine_acr=450)], "F")["kidney"]["level"] == "high"
    assert risk.assess([L("2025-01-01", creatinine=1.5)], "M")["kidney"]["level"] == "moderate"
    assert risk.assess([L("2025-01-01", creatinine=2.4)], "M")["kidney"]["level"] == "high"


def test_appointment_slots():
    from app.services import appointments as ap
    d = date(2026, 11, 23)  # Monday
    starts = [s.strftime("%H:%M") for s in ap.slot_starts(d)]
    assert starts[0] == "10:00" and starts[1] == "10:40" and "13:20" not in starts and "14:00" in starts
    assert ap.slot_starts(date(2026, 11, 22)) == []  # Sunday
    now = datetime(2026, 11, 20, 9, 0)
    assert ap.is_valid_slot(datetime(2026, 11, 23, 10, 0), now) is None
    assert ap.is_valid_slot(datetime(2026, 11, 23, 10, 5), now)
    assert ap.is_valid_slot(datetime(2026, 11, 20, 9, 0), now)
    assert ap.is_valid_slot(datetime(2027, 3, 1, 10, 0), now)


def test_kidney_always_insufficient_without_kidney_markers():
    r = risk.assess([L("2025-01-01", uric_acid=9.5)], "M")
    assert r["kidney"]["level"] == "insufficient"
    assert "Insufficient data for kidney risk assessment" in r["kidney"]["message"]


def test_heart_levels():
    assert risk.assess([L("2025-01-01", total_cholesterol=170, ldl=80, hdl=55, triglycerides=110)], "M")["heart"]["level"] == "low"
    assert risk.assess([L("2025-01-01", total_cholesterol=210, ldl=120, hdl=55, triglycerides=110)], "M")["heart"]["level"] == "moderate"
    assert risk.assess([L("2025-01-01", total_cholesterol=260, ldl=170, hdl=35, triglycerides=220)], "M")["heart"]["level"] == "high"
    assert risk.assess([L("2025-01-01", ldl=120)], "M")["heart"]["level"] == "insufficient"
    assert risk.assess([], "M")["heart"]["level"] == "insufficient"


def test_low_hdl_alone_is_at_least_moderate():
    r = risk.assess([L("2025-01-01", total_cholesterol=150, ldl=70, hdl=13, triglycerides=100)], "M")["heart"]
    assert r["level"] == "moderate"


def test_liver_levels_and_source_date():
    assert risk.assess([L("2025-01-01", sgot=30, sgpt=28, ggtp=40)], "F")["liver"]["level"] == "low"
    mod = risk.assess([L("2025-01-01", sgot=30, sgpt=55)], "F")["liver"]
    assert mod["level"] == "moderate" and mod["source_date"] == "2025-01-01"
    assert risk.assess([L("2025-01-01", sgot=150, sgpt=130)], "F")["liver"]["level"] == "high"
    assert risk.assess([L("2025-01-01", ggtp=80)], "F")["liver"]["level"] == "insufficient"


def test_risk_has_dates_and_disclaimer():
    r = risk.assess([L("2025-03-04", sgot=30, sgpt=30)], "M", today=date(2026, 1, 1))
    assert r["prediction_date"] == "2026-01-01" and "not a medical diagnosis" in r["disclaimer"].lower()


def test_cleaning_ehc_and_linkage():
    raw = pd.DataFrame({"TRUNC(SPEC_COLLTD_DATE_TIME)": ["2024-01-01", "2024-01-01", "2025-01-01"], "PATIENT_ID": ["KH1000000001"] * 3,
                        "SEX": ["M"] * 3, "AGE": [50, 50, 51], "CONSULTANT_CODE": ["EHC"] * 3, "PRACTITIONER_NAME": ["EHC"] * 3,
                        "'FBS'": [100, 100, 5000], "'HBA1C'": [5.5, 5.5, 6.0]})
    df, rep = dc.clean_ehc(raw)
    assert len(df) == 2 and rep["duplicate_patient_date_rows_dropped"] == 1
    assert rep["implausible_values_set_to_null"] == {"fbs": 1}
    assert df["hospital_number"].iloc[0] == "1000000001"


# ------------------------------------------------------------------ published risk equations
VIT = {"systolic": 140, "diastolic": 90, "on_bp_treatment": False, "smoker": False}


def test_kfre_probabilities_and_explanation():
    r = risk.assess([L("2025-01-01", egfr=35, urine_acr=300)], "M", age=60)["kidney"]
    p2, p5 = (x["value"] for x in r["probabilities"])
    assert 0 < p2 < p5 < 100 and r["explain"][0]["items"]
    # higher ACR must push risk up
    worse = risk.assess([L("2025-01-01", egfr=35, urine_acr=900)], "M", age=60)["kidney"]["probabilities"][1]["value"]
    assert worse > p5


def test_kfre_not_used_when_egfr_normal_or_acr_missing():
    assert risk.assess([L("2025-01-01", egfr=90, urine_acr=20)], "F", age=50)["kidney"]["probabilities"] == []
    r = risk.assess([L("2025-01-01", egfr=40)], "F", age=50)["kidney"]
    assert r["probabilities"] == [] and "ACR" in r["message"]


def test_egfr_calculated_from_creatinine():
    assert 88 <= risk.ckd_epi_2021(1.0, 50, "M") <= 95
    assert risk.assess([L("2025-01-01", creatinine=3.0)], "M", age=60)["kidney"]["level"] == "high"


def test_framingham_needs_bp_and_is_monotonic():
    labs = [L("2025-01-01", total_cholesterol=210, hdl=40)]
    assert risk.assess(labs, "M", age=55)["heart"]["probabilities"] == []
    r = risk.assess(labs, "M", age=55, vitals=VIT)["heart"]
    assert r["probabilities"][0]["label"] == "10-year"
    smoker = risk.assess(labs, "M", age=55, vitals={**VIT, "smoker": True})["heart"]["probabilities"][0]["value"]
    assert smoker > r["probabilities"][0]["value"]


def test_shap_contributions_sum_to_log_ratio():
    f = risk.framingham("M", 55, 210, 40, 140, False, False, False)
    assert abs(sum(f["parts"].values()) - (  # sum of effects equals LP minus reference LP
        risk.FRAM["M"]["age"] * (risk.log(55) - risk.log(50)) + risk.FRAM["M"]["tc"] * (risk.log(210) - risk.log(180))
        + risk.FRAM["M"]["hdl"] * (risk.log(40) - risk.log(55)) + risk.FRAM["M"]["sbp_u"] * (risk.log(140) - risk.log(115)))) < 1e-9


def test_liver_fib4_and_hsi():
    r = risk.assess([L("2025-01-01", sgot=45, sgpt=60, platelets=150)], "F", age=50, bmi=31)["liver"]
    labels = {s["label"] for s in r["scores"]}
    assert labels == {"FIB-4 (fibrosis)", "Hepatic Steatosis Index"} and len(r["explain"]) == 2
    assert risk.fib4(50, 45, 60, 150)["score"] == round(50 * 45 / (150 * 60 ** 0.5), 2)


def test_pdf_value_parsing_and_units():
    from app.services import lab_extract as le
    txt = "HbA1c 7.4 %\nFasting Blood Sugar 142 mg/dL\nTotal Cholesterol 5.5 mmol/L\nHDL Cholesterol 38\nCholesterol/HDL Ratio 5.6\n" \
          "Serum Creatinine 1.6 mg/dL\nUrine Albumin/Creatinine Ratio 120\nPlatelet Count 1.8 Lakh/cumm\nSGPT (ALT) 62 U/L\nSample Collected: 12/03/2026"
    v = le.parse_values(txt)
    assert v["hba1c"] == 7.4 and v["fbs"] == 142 and v["hdl"] == 38 and v["creatinine"] == 1.6 and v["urine_acr"] == 120
    assert abs(v["total_cholesterol"] - 212.7) < 1 and v["platelets"] == 180 and v["sgpt"] == 62
    assert le.parse_date(txt) == date(2026, 3, 12)
