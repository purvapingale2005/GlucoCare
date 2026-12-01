"""Read lab values out of a text-based PDF report (no typing needed).

Works line by line: finds a test name, takes the first number after it as the result, converts common
alternative units and rejects implausible numbers. Scanned (image-only) PDFs contain no text and are not read.
The doctor should still compare the extracted values with the report.
"""
from __future__ import annotations

import io
import re
from datetime import date

# (key, include pattern, exclude pattern). Order matters: specific names first.
RULES = [
    ("urine_acr", r"albumin\s*[/\-]?\s*creatinine|\bu?acr\b|micro\s*albumin.*creatinine", None),
    ("hba1c", r"hba1c|hb\s*a1c|glyc(?:o)?sylated\s*h(?:a)?emoglobin|glycated\s*h(?:a)?emoglobin", None),
    ("ppbs", r"post\s*-?\s*prandial|\bppbs\b|\bppg\b|post\s*meal|\bpp\s*blood", None),
    ("fbs", r"fasting\s*(?:blood\s*|plasma\s*)?(?:glucose|sugar)|\bfbs\b|\bfbg\b|\bfpg\b", None),
    ("ldl", r"\bldl\b", r"\bvldl\b"),
    ("hdl", r"\bhdl\b", r"ratio"),
    ("triglycerides", r"triglyceride|\btg\b", None),
    ("total_cholesterol", r"cholesterol", r"\bhdl\b|\bldl\b|\bvldl\b|non[\s\-]*hdl|ratio"),
    ("sgot", r"\bsgot\b|\bast\b|aspartate", r"ratio"),
    ("sgpt", r"\bsgpt\b|\balt\b|alanine", r"ratio"),
    ("ggtp", r"\bggt\w*\b|gamma\s*glutamyl|gamma\s*gt", None),
    ("egfr", r"\begfr\b|estimated\s*gfr|glomerular\s*filtration", None),
    ("creatinine", r"creatinine", r"albumin|\bacr\b|ratio|clearance"),
    ("platelets", r"platelet|\bplt\b", r"mean|\bmpv\b|distribution|\bpdw\b|crit|large|ratio"),
]
LIMITS = {"hba1c": (3, 20), "fbs": (20, 700), "ppbs": (20, 900), "total_cholesterol": (50, 600), "ldl": (10, 500), "hdl": (5, 150),
          "triglycerides": (20, 2000), "sgot": (1, 3000), "sgpt": (1, 3000), "ggtp": (1, 3000), "creatinine": (0.1, 20),
          "egfr": (1, 200), "urine_acr": (0, 5000), "platelets": (5, 2000)}
NUM = re.compile(r"(?<![\w.])(\d{1,6}(?:[.,]\d+)?)")
DATE_PATTERNS = [
    (re.compile(r"(?:collect\w*|sample|reported|report|registered)[^\n\d]{0,25}(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})", re.I), "dmy"),
    (re.compile(r"(?:collect\w*|sample|reported|report|registered)[^\n\d]{0,25}(\d{4})-(\d{2})-(\d{2})", re.I), "ymd"),
]


def pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((pg.extract_text() or "") for pg in reader.pages[:15])
    except Exception:
        return ""


def _convert(key: str, v: float, line: str) -> float:
    low = line.lower()
    if key == "total_cholesterol" and v < 15:
        v *= 38.67
    elif key == "ldl" and v < 15:
        v *= 38.67
    elif key == "hdl" and v < 5:
        v *= 38.67
    elif key == "triglycerides" and v < 10:
        v *= 88.57
    elif key == "creatinine" and v > 20 and ("mol" in low or v > 30):
        v /= 88.4
    elif key in ("fbs", "ppbs") and v < 25 and "mmol" in low:
        v *= 18.0
    elif key == "hba1c" and v > 20:
        v = v / 10.929 + 2.15  # IFCC mmol/mol -> NGSP %
    elif key == "platelets":
        if "lakh" in low or "lac" in low:
            v *= 100
        elif v > 5000:
            v /= 1000  # per µL -> ×10³/µL
    return round(v, 2)


def parse_values(text: str) -> dict[str, float]:
    found: dict[str, float] = {}
    lines = [ln.strip() for ln in text.splitlines()]
    for i, line in enumerate(lines):
        if not line:
            continue
        for key, inc, exc in RULES:
            if key in found:
                continue
            m = re.search(inc, line, re.I)
            if not m or (exc and re.search(exc, line, re.I)):
                continue
            tail = line[m.end():]
            n = NUM.search(tail)
            if not n:  # table layouts put the result on one of the next lines
                for nxt in lines[i + 1:i + 3]:
                    if re.match(r"^[<>]?\s*\d", nxt):
                        n = NUM.search(nxt)
                        line = f"{line} {nxt}"
                        break
            if not n:
                continue
            try:
                v = _convert(key, float(n.group(1).replace(",", ".")), line)
            except ValueError:
                continue
            lo, hi = LIMITS[key]
            if lo <= v <= hi:
                found[key] = v
            break  # one test per line
    return found


def parse_date(text: str) -> date | None:
    for rx, order in DATE_PATTERNS:
        m = rx.search(text)
        if m:
            try:
                a, b, c = (int(x) for x in m.groups())
                d = date(c, b, a) if order == "dmy" else date(a, b, c)
                if d <= date.today():
                    return d
            except ValueError:
                pass
    return None


def extract_pdf(data: bytes) -> tuple[dict[str, float], date | None]:
    text = pdf_text(data)
    return (parse_values(text), parse_date(text)) if text.strip() else ({}, None)