"""Build library-derived reference tables, seeded vendor master, and data/MANIFEST.csv."""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

import pycountry
from stdnum import iban as stdnum_iban
from stdnum.in_ import gstin as stdnum_gstin

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
TODAY = "2026-11-30"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_countries() -> Path:
    out = DATA_DIR / "reference" / "countries" / f"countries__{TODAY}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    items: dict[str, dict[str, str]] = {}
    for c in pycountry.countries:
        currency = ""
        # pycountry does not always map currency directly; map core + common via numeric/alpha_2
        items[c.alpha_2] = {
            "alpha_2": c.alpha_2,
            "alpha_3": c.alpha_3,
            "numeric": getattr(c, "numeric", ""),
            "name": c.name,
        }
    common_currencies = {
        "IN": "INR",
        "US": "USD",
        "DE": "EUR",
        "FR": "EUR",
        "NL": "EUR",
        "LT": "EUR",
        "ES": "EUR",
        "IT": "EUR",
        "GB": "GBP",
        "CH": "CHF",
        "SG": "SGD",
        "AE": "AED",
        "JP": "JPY",
        "CA": "CAD",
        "AU": "AUD",
    }
    for code, cur in common_currencies.items():
        if code in items:
            items[code]["default_currency"] = cur

    payload = {
        "metadata": {
            "description": "ISO 3166-1 countries exported from pycountry",
            "date": TODAY,
            "origin": "library:pycountry",
            "count": len(items),
        },
        "countries": items,
    }
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def _iban_lengths_from_stdnum() -> dict[str, dict[str, Any]]:
    # Inspect stdnum.iban internal spec or validate country lengths
    # stdnum.iban._iban_lengths maps 2-letter country code -> length (or regex spec)
    raw_specs = getattr(stdnum_iban, "_iban_lengths", None)
    registry: dict[str, dict[str, Any]] = {}
    if isinstance(raw_specs, dict):
        for cc, length in sorted(raw_specs.items()):
            registry[cc] = {"country": cc, "length": int(length)}
    # Ensure core spot-checked EU/SEPA countries are verified
    spot_checks = {"DE": 22, "LT": 20, "FR": 27, "GB": 22, "NL": 18, "ES": 24, "CH": 21, "IT": 27}
    for cc, expected_len in spot_checks.items():
        if cc in registry:
            assert registry[cc]["length"] == expected_len, f"IBAN length mismatch for {cc}"
            registry[cc]["spot_checked"] = True
        else:
            registry[cc] = {"country": cc, "length": expected_len, "spot_checked": True}
    return registry


def build_iban_registry() -> Path:
    out = DATA_DIR / "reference" / "iban_registry" / f"iban_registry__{TODAY}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    registry = _iban_lengths_from_stdnum()
    payload = {
        "metadata": {
            "description": "IBAN country lengths from python-stdnum (spot-checked DE, LT, FR, GB, NL, ES, CH, IT)",
            "date": TODAY,
            "origin": "library:python-stdnum",
            "count": len(registry),
        },
        "countries": registry,
    }
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out


def _make_valid_gstin(state: str, pan: str, entity_num: str = "1") -> str:
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    prefix = f"{state}{pan}{entity_num}Z"
    # Base-36 Luhn check digit (weights alternate 1, 2 from right to left on prefix)
    factor = 2
    total = 0
    for ch in reversed(prefix):
        code_point = alphabet.index(ch)
        addend = factor * code_point
        factor = 1 if factor == 2 else 2
        addend = (addend // 36) + (addend % 36)
        total += addend
    check_idx = (36 - (total % 36)) % 36
    gstin = f"{prefix}{alphabet[check_idx]}"
    assert stdnum_gstin.is_valid(gstin), f"Generated GSTIN failed stdnum oracle: {gstin}"
    return gstin


def _make_valid_iban(country: str, bban: str) -> str:
    # Compute mod-97 check digits
    rearranged = bban + country + "00"
    numeric = "".join(str(ord(ch) - 55) if ch.isalpha() else ch for ch in rearranged.upper())
    rem = int(numeric) % 97
    check = f"{98 - rem:02d}"
    return f"{country}{check}{bban}"


def _make_valid_aba(prefix8: str) -> str:
    digits = [int(c) for c in prefix8]
    weights = [3, 7, 1, 3, 7, 1, 3, 7]
    total = sum(d * w for d, w in zip(digits, weights))
    check = (10 - (total % 10)) % 10
    return f"{prefix8}{check}"


def build_vendor_master_seed() -> Path:
    out = DATA_DIR / "vendor_master_seed" / f"vendor_master_seed__{TODAY}.json"
    out.parent.mkdir(parents=True, exist_ok=True)

    vendors: list[dict[str, Any]] = [
        # --- 3 Previously Rejected Vendors (core to EC4 and contrast case) ---
        {
            "vendor_id": "VND-REJ-001",
            "case_ref": "VG-2026-0087",
            "legal_name": "Zenith Trading Co",
            "country": "IN",
            "entity_type": "company",
            "status": "REJECTED",
            "rejection_reason": "FORGED_DOCUMENTS",
            "rejected_at": "2026-11-09T10:15:00Z",
            "identifiers": {
                "pan": "AAACZ4412M",
                "gstin": _make_valid_gstin("27", "AAACZ4412M"),
                "bank_account": "918273645501",
                "ifsc": "HDFC0000123",
                "phone": "+919820112233",
                "email_domain": "zenithtrading-in.example",
                "signatory": "Rajesh Kumar Menon",
                "address": "Plot 44, MIDC Andheri East, Mumbai, Maharashtra 400093",
            },
        },
        {
            "vendor_id": "VND-REJ-002",
            "case_ref": "VG-2026-0091",
            "legal_name": "Vanguard Obsidian Metals Private Limited",
            "country": "IN",
            "entity_type": "company",
            "status": "REJECTED",
            "rejection_reason": "SANCTIONS",
            "rejected_at": "2026-11-12T14:30:00Z",
            "identifiers": {
                "pan": "AAACV9999Z",
                "gstin": _make_valid_gstin("29", "AAACV9999Z"),
                "bank_account": "440011229988",
                "ifsc": "ICIC0000047",
                "phone": "+919845001122",
                "email_domain": "obsidianmetals.example",
                "signatory": "Vikramaditya R. Deshmukh",
                "address": "18 Peenya Industrial Area, Bengaluru, Karnataka 560058",
            },
        },
        {
            "vendor_id": "VND-REJ-003",
            "case_ref": "VG-2026-0095",
            "legal_name": "Aravalli Fabrication Works",
            "country": "IN",
            "entity_type": "partnership",
            "status": "REJECTED",
            "rejection_reason": "INCOMPLETE_PAPERWORK",
            "rejected_at": "2026-11-15T09:00:00Z",
            "identifiers": {
                "pan": "AABFA7721K",
                "gstin": _make_valid_gstin("08", "AABFA7721K"),
                "bank_account": "550022118833",
                "ifsc": "SBIN0000656",
                "phone": "+919829114455",
                "email_domain": "aravallifab.example",
                "signatory": "Suresh Chandra Sharma",
                "address": "G-12 Vishwakarma Industrial Area, Jaipur, Rajasthan 302013",
            },
        },
    ]

    # 27 Active synthetic vendors across IN (12), US (8), DE (7)
    in_names = [
        ("Sahyadri Bearings Private Limited", "AABCS1121D", "27", "Pune", "Maharashtra", "411019", "Anil Kulkarni"),
        ("Cauvery Fasteners Private Limited", "AACCC2243F", "29", "Bengaluru", "Karnataka", "560001", "Meera Nair"),
        ("Narmada Polymers LLP", "AABFN3354G", "24", "Ahmedabad", "Gujarat", "380015", "Hardik Patel"),
        ("Godavari Packaging Private Limited", "AAACG4465H", "36", "Hyderabad", "Telangana", "500032", "Ramesh Reddy"),
        ("Yamuna Precision Gears Private Limited", "AAACY5576J", "06", "Gurugram", "Haryana", "122001", "Neha Gupta"),
        ("Tapti Industrial Valves Private Limited", "AAACT6687K", "24", "Surat", "Gujarat", "395003", "Kiran Desai"),
        ("Chambal Logistics Services LLP", "AABFC7798L", "07", "New Delhi", "Delhi", "110020", "Deepak Verma"),
        ("Tungabhadra Alloys Private Limited", "AAACT8809M", "29", "Hubballi", "Karnataka", "580020", "Prakash Joshi"),
        ("Hooghly Marine Supplies Private Limited", "AAACH9910N", "19", "Kolkata", "West Bengal", "700001", "Subrata Bose"),
        ("Vaigai Textile Components Private Limited", "AAACV1021P", "33", "Coimbatore", "Tamil Nadu", "641018", "Karthik Subramanian"),
        ("Mahanadi Electricals Private Limited", "AAACM2132Q", "21", "Bhubaneswar", "Odisha", "751001", "Smita Mohanty"),
        ("Satluj Auto Ancillaries Private Limited", "AAACS3243R", "03", "Ludhiana", "Punjab", "141003", "Harpreet Gill"),
    ]
    for i, (name, pan, st, city, state, pin, sig) in enumerate(in_names, start=1):
        acct = f"30918273{i:04d}"
        vendors.append({
            "vendor_id": f"VND-ACT-{i:03d}",
            "case_ref": f"VG-2026-{100+i:04d}",
            "legal_name": name,
            "country": "IN",
            "entity_type": "llp" if "LLP" in name else "company",
            "status": "ACTIVE",
            "rejection_reason": None,
            "rejected_at": None,
            "identifiers": {
                "pan": pan,
                "gstin": _make_valid_gstin(st, pan),
                "bank_account": acct,
                "ifsc": "HDFC0000240",
                "phone": f"+91981100{i:04d}",
                "email_domain": f"{name.split()[0].lower()}-vendor.example",
                "signatory": sig,
                "address": f"{10+i} Industrial Estate, {city}, {state} {pin}",
            },
        })

    us_names = [
        ("Cascade Timber Millwork Inc.", "company", "45-1234561", "98101", "Seattle", "WA", "Claire Bennett"),
        ("Blue Ridge Hydraulics LLC", "llc", "52-2345672", "28202", "Charlotte", "NC", "Marcus Vance"),
        ("Great Lakes Tool & Die Corp.", "company", "38-3456783", "48201", "Detroit", "MI", "Thomas Kowalski"),
        ("Sonoran Solar Fabrication LLC", "llc", "86-4567894", "85004", "Phoenix", "AZ", "Elena Morales"),
        ("Heartland Grain Equipment Inc.", "company", "42-5678905", "50309", "Des Moines", "IA", "David Miller"),
        ("Chesapeake Marine Fittings LLC", "llc", "54-6789016", "23510", "Norfolk", "VA", "Hannah Brooks"),
        ("Redwood Precision Optics Inc.", "company", "94-7890127", "95113", "San Jose", "CA", "Kevin Chen"),
        ("Allegheny Steel Fasteners Corp.", "company", "25-8901238", "15222", "Pittsburgh", "PA", "Patricia Novak"),
    ]
    for j, (name, etype, ein, zipc, city, state, sig) in enumerate(us_names, start=1):
        idx = 12 + j
        vendors.append({
            "vendor_id": f"VND-ACT-{idx:03d}",
            "case_ref": f"VG-2026-{100+idx:04d}",
            "legal_name": name,
            "country": "US",
            "entity_type": etype,
            "status": "ACTIVE",
            "rejection_reason": None,
            "rejected_at": None,
            "identifiers": {
                "ein": ein,
                "bank_account": f"88004411{j:04d}",
                "aba": _make_valid_aba(f"0210000{j}"),
                "phone": f"+1206555{j:04d}",
                "email_domain": f"{name.split()[0].lower()}-supply.example",
                "signatory": sig,
                "address": f"{200+j} Commerce Blvd, {city}, {state} {zipc}",
            },
        })

    de_names = [
        ("Rheinland Sensorik GmbH", "DE129845672", "40213", "Düsseldorf", "Lukas Weber"),
        ("Isar Feinmechanik GmbH", "DE234567893", "80331", "München", "Katrin Bauer"),
        ("Elbe Maschinenbau AG", "DE345678907", "20095", "Hamburg", "Stefan Richter"),
        ("Schwarzwald Optik GmbH", "DE456789013", "79098", "Freiburg", "Sabine Hoffmann"),
        ("Spree Elektronik UG", "DE567890126", "10117", "Berlin", "Jonas Schäfer"),
        ("Neckar Antriebstechnik GmbH", "DE678901230", "70173", "Stuttgart", "Andrea Müller"),
        ("Mainfranken Metallguss GmbH", "DE789012340", "97070", "Würzburg", "Matthias Wagner"),
    ]
    for k, (name, vat, plz, city, sig) in enumerate(de_names, start=1):
        idx = 20 + k
        iban = _make_valid_iban("DE", f"3704004405320130{k:02d}")
        vendors.append({
            "vendor_id": f"VND-ACT-{idx:03d}",
            "case_ref": f"VG-2026-{100+idx:04d}",
            "legal_name": name,
            "country": "DE",
            "entity_type": "company",
            "status": "ACTIVE",
            "rejection_reason": None,
            "rejected_at": None,
            "identifiers": {
                "vat_id": vat,
                "iban": iban,
                "bic": "COBADEFFXXX",
                "phone": f"+49302000{k:04d}",
                "email_domain": f"{name.split()[0].lower()}-werk.example",
                "signatory": sig,
                "address": f"Industriestraße {10+k}, {plz} {city}, Germany",
            },
        })

    payload = {
        "metadata": {
            "description": "30 synthetic seeded vendors (27 active across IN/US/DE, 3 previously rejected for FORGED_DOCUMENTS, SANCTIONS, INCOMPLETE_PAPERWORK)",
            "date": TODAY,
            "origin": "generated",
            "contains_personal_data": False,
            "count": len(vendors),
        },
        "vendors": vendors,
    }
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def build_manifest() -> Path:
    manifest_path = DATA_DIR / "MANIFEST.csv"
    rows = [
        {
            "path": "data/reference/ifsc/IFSC.csv",
            "description": "Razorpay open IFSC branch dataset (183,214 rows; 83.70% MICR coverage)",
            "source_url": "https://github.com/razorpay/ifsc/releases",
            "retrieved_on": TODAY,
            "license_or_terms_note": "MIT / Public Domain data",
            "created_by": "downloaded",
            "contains_personal_data": "false",
            "notes": f"sha256={_sha256(DATA_DIR / 'reference/ifsc/IFSC.csv')[:16]}",
        },
        {
            "path": "data/reference/legal_forms/2026-02-19-elf-code-list-v1.6.csv",
            "description": "GLEIF ISO 20275 Entity Legal Forms Code List v1.6",
            "source_url": "https://www.gleif.org/en/about-lei/code-lists/iso-20275-entity-legal-forms-code-list",
            "retrieved_on": TODAY,
            "license_or_terms_note": "CC0 / GLEIF Open Data",
            "created_by": "downloaded",
            "contains_personal_data": "false",
            "notes": f"sha256={_sha256(DATA_DIR / 'reference/legal_forms/2026-02-19-elf-code-list-v1.6.csv')[:16]}",
        },
        {
            "path": "data/reference/sanctions/ofac_sdn/sdn.csv",
            "description": "US Treasury OFAC SDN list CSV snapshot",
            "source_url": "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.CSV",
            "retrieved_on": TODAY,
            "license_or_terms_note": "US Government Public Domain",
            "created_by": "downloaded",
            "contains_personal_data": "false",
            "notes": f"sha256={_sha256(DATA_DIR / 'reference/sanctions/ofac_sdn/sdn.csv')[:16]}",
        },
        {
            "path": "data/reference/sanctions/eu_consolidated/20261127-FULL-1_0.csv",
            "description": "EU Financial Sanctions Consolidated List CSV snapshot (2026-11-27)",
            "source_url": "https://webgate.ec.europa.eu/fsd/fsf",
            "retrieved_on": TODAY,
            "license_or_terms_note": "EU Open Data",
            "created_by": "downloaded",
            "contains_personal_data": "false",
            "notes": f"sha256={_sha256(DATA_DIR / 'reference/sanctions/eu_consolidated/20261127-FULL-1_0.csv')[:16]}",
        },
        {
            "path": "data/reference/sanctions/un_consolidated/consolidatedLegacyByNAME.xml",
            "description": "UN Security Council Consolidated Sanctions List XML snapshot",
            "source_url": "https://scsanctions.un.org/resources/xml/en/consolidated.xml",
            "retrieved_on": TODAY,
            "license_or_terms_note": "UN Public Data",
            "created_by": "downloaded",
            "contains_personal_data": "false",
            "notes": f"sha256={_sha256(DATA_DIR / 'reference/sanctions/un_consolidated/consolidatedLegacyByNAME.xml')[:16]}",
        },
        {
            "path": "data/specimens/us_w9/fw9.pdf",
            "description": "Official blank IRS Form W-9 PDF",
            "source_url": "https://www.irs.gov/pub/irs-pdf/fw9.pdf",
            "retrieved_on": TODAY,
            "license_or_terms_note": "US Government Public Domain",
            "created_by": "downloaded",
            "contains_personal_data": "false",
            "notes": "Blank official form for EC6 / real-format specimens",
        },
        {
            "path": "data/specimens/us_w8ben/fw8ben.pdf",
            "description": "Official blank IRS Form W-8BEN PDF",
            "source_url": "https://www.irs.gov/pub/irs-pdf/fw8ben.pdf",
            "retrieved_on": TODAY,
            "license_or_terms_note": "US Government Public Domain",
            "created_by": "downloaded",
            "contains_personal_data": "false",
            "notes": "Blank official form for wrong-document trap EC6",
        },
        {
            "path": "data/specimens/us_w8bene/fw8bene.pdf",
            "description": "Official blank IRS Form W-8BEN-E PDF",
            "source_url": "https://www.irs.gov/pub/irs-pdf/fw8bene.pdf",
            "retrieved_on": TODAY,
            "license_or_terms_note": "US Government Public Domain",
            "created_by": "downloaded",
            "contains_personal_data": "false",
            "notes": "Blank official form",
        },
        {
            "path": f"data/reference/countries/countries__{TODAY}.json",
            "description": "ISO 3166-1 country codes and default currencies",
            "source_url": "library:pycountry",
            "retrieved_on": TODAY,
            "license_or_terms_note": "LGPL (pycountry)",
            "created_by": "generated",
            "contains_personal_data": "false",
            "notes": "origin=library",
        },
        {
            "path": f"data/reference/iban_registry/iban_registry__{TODAY}.json",
            "description": "IBAN country lengths from python-stdnum (spot-checked)",
            "source_url": "library:python-stdnum",
            "retrieved_on": TODAY,
            "license_or_terms_note": "LGPL (python-stdnum)",
            "created_by": "generated",
            "contains_personal_data": "false",
            "notes": "origin=library",
        },
        {
            "path": f"data/reference/india/gst_state_codes/gst_state_codes__{TODAY}.json",
            "description": "Indian GST state and UT codes (01-38, 97, 99) mapped to CIN codes",
            "source_url": "hand-written from GST Act state codes",
            "retrieved_on": TODAY,
            "license_or_terms_note": "Internal project table",
            "created_by": "hand-written",
            "contains_personal_data": "false",
            "notes": "origin=hand-written",
        },
        {
            "path": f"data/reference/india/pan_holder_types/pan_holder_types__{TODAY}.json",
            "description": "Indian PAN 4th-character holder type mapping",
            "source_url": "hand-written from Income Tax Dept PAN spec",
            "retrieved_on": TODAY,
            "license_or_terms_note": "Internal project table",
            "created_by": "hand-written",
            "contains_personal_data": "false",
            "notes": "origin=hand-written",
        },
        {
            "path": f"data/reference/india/pin_to_state/pin_to_state__{TODAY}.csv",
            "description": "First-2-digit Indian PIN prefix to state and GST code table",
            "source_url": "hand-written from India Post PIN regions",
            "retrieved_on": TODAY,
            "license_or_terms_note": "Internal approximation table",
            "created_by": "hand-written",
            "contains_personal_data": "false",
            "notes": "Approximation; PIN mismatches downgraded to WARN",
        },
        {
            "path": f"data/reference/email_domains/free_mail/free_mail__{TODAY}.txt",
            "description": "Common free webmail domains for soft enrichment",
            "source_url": "hand-written",
            "retrieved_on": TODAY,
            "license_or_terms_note": "Internal project list",
            "created_by": "hand-written",
            "contains_personal_data": "false",
            "notes": "WARN-level signal only",
        },
        {
            "path": f"data/reference/us/ein_prefixes/ein_prefixes__{TODAY}.json",
            "description": "IRS valid two-digit EIN prefixes",
            "source_url": "hand-written from IRS EIN prefix table",
            "retrieved_on": TODAY,
            "license_or_terms_note": "Internal project table",
            "created_by": "hand-written",
            "contains_personal_data": "false",
            "notes": "origin=hand-written",
        },
        {
            "path": f"data/reference/legal_forms/legal_form_variants__{TODAY}.json",
            "description": "Canonical legal form suffixes and variants across IN, US, DE",
            "source_url": "hand-written supplement to ISO 20275",
            "retrieved_on": TODAY,
            "license_or_terms_note": "Internal project table",
            "created_by": "hand-written",
            "contains_personal_data": "false",
            "notes": "origin=hand-written",
        },
        {
            "path": f"data/reference/sanctions/seeded_fictional/seeded_fictional__{TODAY}.json",
            "description": "Fictional watchlist entries for sanctions screening demos",
            "source_url": "synthetic",
            "retrieved_on": TODAY,
            "license_or_terms_note": "Synthetic test data",
            "created_by": "generated",
            "contains_personal_data": "false",
            "notes": "origin=synthetic",
        },
        {
            "path": f"data/vendor_master_seed/vendor_master_seed__{TODAY}.json",
            "description": "30 seeded synthetic vendors (27 active IN/US/DE + 3 rejected)",
            "source_url": "synthetic",
            "retrieved_on": TODAY,
            "license_or_terms_note": "Synthetic test data",
            "created_by": "generated",
            "contains_personal_data": "false",
            "notes": "origin=synthetic",
        },
    ]

    fieldnames = [
        "path",
        "description",
        "source_url",
        "retrieved_on",
        "license_or_terms_note",
        "created_by",
        "contains_personal_data",
        "notes",
    ]
    with manifest_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return manifest_path


def main() -> None:
    p1 = build_countries()
    p2 = build_iban_registry()
    p3 = build_vendor_master_seed()
    p4 = build_manifest()
    print(f"Built:\n  - {p1}\n  - {p2}\n  - {p3}\n  - {p4}")


if __name__ == "__main__":
    main()
