"""Generate ~300 synthetic labeled name pairs and calibrate S5 name-matching thresholds."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.reconcile.names import score_company_names  # noqa: E402


def generate_name_pairs() -> list[dict[str, Any]]:
    pairs: list[dict[str, Any]] = []

    base_entities = [
        ("Kaveri Precision Tooling Private Limited", "Kaveri Precision Tooling Pvt. Ltd."),
        ("Sahyadri Bearings Private Limited", "Sahyadri Bearings Pvt Ltd"),
        ("Narmada Polymers LLP", "Narmada Polymers Limited Liability Partnership"),
        ("Godavari Packaging Private Limited", "Godavari Packaging P. Ltd."),
        ("Meridian Präzisionsteile GmbH", "Meridian Praezisionsteile GmbH"),
        ("Neckar Antriebstechnik GmbH", "Neckar Antriebstechnik G.m.b.H."),
        ("Müller Maschinenbau GmbH", "Mueller Maschinenbau GmbH"),
        ("Spree Elektronik UG", "Spree Elektronik Unternehmergesellschaft"),
        ("Orion Freight Solutions Inc.", "Orion Freight Solutions Incorporated"),
        ("Cascade Timber Millwork Inc.", "Cascade Timber Millwork Inc"),
        ("Blue Ridge Hydraulics LLC", "Blue Ridge Hydraulics Limited Liability Company"),
        ("Cedar Ridge Supply LLC", "Cedar Ridge Supply L.L.C."),
        ("Hooghly Marine & Logistics Pvt Ltd", "Hooghly Marine and Logistics Private Limited"),
        ("Tapti Industrial Valves Private Limited", "Tapti Industrial Valves Pvt. Ltd."),
        ("Chambal Logistics Services LLP", "Chambal Logistics Services L.L.P."),
    ]

    # 1. Same entity / benign suffix & transliteration variations (~90 pairs)
    for idx in range(6):
        for a, b in base_entities:
            variant_b = b if idx % 2 == 0 else b.upper()
            pairs.append({"name_a": a, "name_b": variant_b, "label": "same", "category": "benign_variation"})

    # 2. Borderline variations (~60 pairs: abbreviation, minor word swap, partial descriptor)
    borderline_templates = [
        ("Kaveri Precision Tooling Pvt Ltd", "Kaveri Precision Components Pvt Ltd", "different"),
        ("Zenith Trading Co", "Zenith Traders LLP", "different"),
        ("Sahyadri Bearings Pvt Ltd", "Sahyadri Industrial Bearings Pvt Ltd", "same"),
        ("Cascade Timber Millwork Inc", "Cascade Timberworks Inc", "same"),
        ("Blue Ridge Hydraulics LLC", "Blue Ridge Fluid Systems LLC", "different"),
        ("Rheinland Sensorik GmbH", "Rheinland Sensorik & Technik GmbH", "same"),
        ("Isar Feinmechanik GmbH", "Isar Mechanik GmbH", "different"),
        ("Redwood Precision Optics Inc", "Redwood Optical Systems Inc", "different"),
        ("Vaigai Textile Components Pvt Ltd", "Vaigai Textiles Pvt Ltd", "different"),
        ("Elbe Maschinenbau AG", "Elbe Anlagenbau AG", "different"),
    ]
    for _ in range(6):
        for a, b, lbl in borderline_templates:
            pairs.append({"name_a": a, "name_b": b, "label": lbl, "category": "borderline"})

    # 3. Hostile near-miss / lookalike (~75 pairs)
    hostile = [
        ("Orion Freight Solutions Inc", "Orion Express", "different"),
        ("Meridian Präzisionsteile GmbH", "Brandt Holdings Ltd", "different"),
        ("Kaveri Precision Tooling Pvt Ltd", "Kavery Trading Corp", "different"),
        ("Sunrise Landscaping", "Sunset Landscaping Services", "different"),
        ("Great Lakes Tool & Die Corp", "Great Lakes Logistics LLC", "different"),
        ("Godavari Packaging Pvt Ltd", "Godavari Traders LLP", "different"),
        ("Mahanadi Electricals Pvt Ltd", "Mahanadi Power & Coal Ltd", "different"),
        ("Sonoran Solar Fabrication LLC", "Sonoran Desert Metals LLC", "different"),
        ("Chesapeake Marine Fittings LLC", "Chesapeake Bay Imports Inc", "different"),
        ("Schwarzwald Optik GmbH", "Schwarzwald Holzhandel GmbH", "different"),
        ("Mainfranken Metallguss GmbH", "Mainfranken Bau GmbH", "different"),
        ("Yamuna Precision Gears Pvt Ltd", "Yamuna Auto Spares Pvt Ltd", "different"),
        ("Satluj Auto Ancillaries Pvt Ltd", "Satluj Agro Exports Pvt Ltd", "different"),
        ("Heartland Grain Equipment Inc", "Heartland Transport Inc", "different"),
        ("Allegheny Steel Fasteners Corp", "Allegheny Valley Mining Corp", "different"),
    ]
    for _ in range(5):
        for a, b, lbl in hostile:
            pairs.append({"name_a": a, "name_b": b, "label": lbl, "category": "hostile_near_miss"})

    # 4. Clearly different (~75 pairs)
    for i in range(75):
        a = base_entities[i % len(base_entities)][0]
        b = base_entities[(i + 5) % len(base_entities)][0]
        pairs.append({"name_a": a, "name_b": b, "label": "different", "category": "different"})

    return pairs


def calibrate_and_save() -> None:
    pairs = generate_name_pairs()
    out_data = ROOT / "data" / "name_pairs" / "labeled" / "name_pairs__2026-11-30.json"
    out_data.parent.mkdir(parents=True, exist_ok=True)
    out_data.write_text(json.dumps({"count": len(pairs), "pairs": pairs}, indent=2, ensure_ascii=False), encoding="utf-8")

    scored = []
    for p in pairs:
        res = score_company_names(p["name_a"], p["name_b"], use_embedder=False)
        scored.append((res.score, p["label"] == "same", p["category"]))

    lines = [
        "# Name-Matching Threshold Calibration Report",
        "",
        f"Total labeled synthetic pairs: **{len(pairs)}**",
        "Configured policy bands: `reject_below < 0.60` · `judge_band = [0.82, 0.93)` · `exact_min >= 0.93`",
        "",
        "| Threshold | Precision | Recall | F1 |",
        "|---:|---:|---:|---:|",
    ]
    for thr in (0.75, 0.80, 0.82, 0.85, 0.88, 0.90, 0.93, 0.95):
        tp = sum(1 for sc, y, _ in scored if sc >= thr and y)
        fp = sum(1 for sc, y, _ in scored if sc >= thr and not y)
        fn = sum(1 for sc, y, _ in scored if sc < thr and y)
        prec = tp / max(1, tp + fp)
        rec = tp / max(1, tp + fn)
        f1 = (2 * prec * rec) / max(1e-9, prec + rec)
        lines.append(f"| {thr:.2f} | {prec:.3f} | {rec:.3f} | {f1:.3f} |")

    report = "\n".join(lines) + "\n"
    out_rep = ROOT / "eval" / "results" / "name_calibration.md"
    out_rep.parent.mkdir(parents=True, exist_ok=True)
    out_rep.write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    calibrate_and_save()
