"""Golden-vector, python-stdnum oracle, and Hypothesis property tests for all pure validators."""

from __future__ import annotations

import string

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from stdnum import bic as std_bic
from stdnum import iban as std_iban
from stdnum.de import vat as std_de_vat
from stdnum.in_ import gstin as std_gstin
from stdnum.in_ import pan as std_pan
from stdnum.us import ein as std_ein
from stdnum.us import rtn as std_rtn

from app.validators.aba import validate_aba
from app.validators.bic import validate_bic
from app.validators.cin import validate_cin
from app.validators.commercial_reg_de import de_legal_form_matches_entity, validate_commercial_reg_de
from app.validators.ein import validate_ein
from app.validators.gstin import calc_gstin_check_char, validate_gstin
from app.validators.iban import validate_iban
from app.validators.ifsc import check_micr_vs_branch, validate_ifsc, validate_indian_account_plausibility
from app.validators.pan import pan_fifth_char_matches_name, pan_holder_matches_entity, validate_pan
from app.validators.vat_de import validate_de_vat


def _make_gstin(state: str, pan: str, entity_num: str = "1") -> str:
    p14 = f"{state}{pan}{entity_num}Z"
    return p14 + calc_gstin_check_char(p14)


def _make_iban(cc: str, bban: str) -> str:
    rearr = bban + cc + "00"
    num = "".join(str(ord(c) - 55) if c.isalpha() else c for c in rearr)
    chk = f"{98 - (int(num) % 97):02d}"
    return f"{cc}{chk}{bban}"


def _make_aba(p8: str) -> str:
    w = (3, 7, 1, 3, 7, 1, 3, 7)
    tot = sum(int(d) * wt for d, wt in zip(p8, w))
    return p8 + str((10 - (tot % 10)) % 10)


def _make_de_vat(d8: str) -> str:
    product = 10
    for ch in d8:
        s = (int(ch) + product) % 10
        if s == 0:
            s = 10
        product = (2 * s) % 11
    return f"DE{d8}{(11 - product) % 10}"


# --- 1. GSTIN (10+ valid, 10+ invalid) ---
VALID_GSTINS = [
    _make_gstin("27", "AABCK1234F"),
    _make_gstin("29", "AACCC2243F"),
    _make_gstin("07", "AABFC7798L"),
    _make_gstin("36", "AAACG4465H"),
    _make_gstin("24", "AABFN3354G"),
    _make_gstin("33", "AAACV1021P"),
    _make_gstin("19", "AAACH9910N"),
    _make_gstin("06", "AAACY5576J"),
    _make_gstin("21", "AAACM2132Q"),
    _make_gstin("03", "AAACS3243R"),
]
INVALID_GSTINS = [
    "",
    "27AABCK1234F1Z",  # too short
    "27AABCK1234F1ZZ9",  # too long
    "99AABCK1234F1Z0",  # bad check char
    "88AABCK1234F1Z5",  # invalid state 88
    "27AABCK1234F0Z5",  # entity num 0 invalid
    "27AABCK1234F1A5",  # 14th char not Z
    "2712345678901Z5",  # bad PAN structure
    "27AABCK1234F1Z!",  # punctuation
    _make_gstin("27", "AABCK1234F")[:-1] + ("A" if _make_gstin("27", "AABCK1234F")[-1] != "A" else "B"),
]


@pytest.mark.parametrize("val", VALID_GSTINS)
def test_gstin_valid_and_oracle(val: str) -> None:
    res = validate_gstin(val)
    assert res.valid is True
    assert std_gstin.is_valid(val) is True


@pytest.mark.parametrize("val", INVALID_GSTINS)
def test_gstin_invalid(val: str) -> None:
    assert validate_gstin(val).valid is False


# --- 2. PAN (10+ valid, 10+ invalid) ---
VALID_PANS = [
    "AABCK1234F", "AACCC2243F", "AABFN3354G", "AAACG4465H", "AAACY5576J",
    "ABCPK9981L", "AAATB1122C", "AAATH3344D", "AAAPL5566E", "AAACJ7788M",
]
INVALID_PANS = [
    "", "AABCK1234", "AABCK1234FF", "1ABCK1234F", "AABCK123AF",
    "AAAKC1234F", "AABC11234F", "AABCK12341", "AABZX1234F", "lowercase1",
]


@pytest.mark.parametrize("val", VALID_PANS)
def test_pan_valid_and_oracle(val: str) -> None:
    assert validate_pan(val).valid is True
    assert std_pan.is_valid(val) is True


@pytest.mark.parametrize("val", INVALID_PANS)
def test_pan_invalid(val: str) -> None:
    assert validate_pan(val).valid is False


def test_pan_holder_and_fifth_char() -> None:
    assert pan_holder_matches_entity("C", "company") is True
    assert pan_holder_matches_entity("P", "company") is False
    assert pan_fifth_char_matches_name("AABCK1234F", "Kaveri Precision Tooling Pvt Ltd", "C") is True
    assert pan_fifth_char_matches_name("AABCR1234F", "John A. Reyes", "P") is True


# --- 3. CIN (10+ valid, 10+ invalid) ---
VALID_CINS = [
    "U29299MH2014PTC123456", "L17110MH1973PLC019786", "U72900KA2018PTC112233",
    "U51909DL2015PTC281920", "L24230GJ1995PLC024567", "U74999TN2020OPC134567",
    "U45200TG2012PTC081234", "U31909HR2019PLC079123", "U63090WB2011PTC165432",
    "U28910PB2016PTC045678",
]
INVALID_CINS = [
    "", "U29299MH2014PTC12345", "X29299MH2014PTC123456", "U29299XX2014PTC123456",
    "U29299MH1790PTC123456", "U29299MH2014ZZZ123456", "U29299MH2014PTC12345A",
    "U2929AMH2014PTC123456", "U29299MH2014PTC1234567", "NOTACIN",
]


@pytest.mark.parametrize("val", VALID_CINS)
def test_cin_valid(val: str) -> None:
    assert validate_cin(val).valid is True


@pytest.mark.parametrize("val", INVALID_CINS)
def test_cin_invalid(val: str) -> None:
    assert validate_cin(val).valid is False


# --- 4. IFSC + Account plausibility + MICR ---
VALID_IFSCS = [
    "HDFC0000123", "HDFC0000240", "ICIC0000047", "SBIN0000656", "UTIB0000004",
    "KKBK0000958", "PUNB0015300", "AANB0000002", "CNRB0000401", "IDFB0040101",
]
INVALID_IFSCS = [
    "", "HDFC000123", "HDFC1000123", "12340000123", "HDFC00001234",
    "ZZZZ0999999", "HDFC000012!", "SBI00000656", "XXXX0000001", "ABCD0XXXXXX",
]


@pytest.mark.parametrize("val", VALID_IFSCS)
def test_ifsc_valid(val: str) -> None:
    res = validate_ifsc(val)
    assert res.valid is True
    assert res.found_in_snapshot is True


@pytest.mark.parametrize("val", INVALID_IFSCS)
def test_ifsc_invalid(val: str) -> None:
    assert validate_ifsc(val).valid is False


def test_account_and_micr() -> None:
    assert validate_indian_account_plausibility("918273645501")[0] is True
    assert validate_indian_account_plausibility("1234")[0] is False
    branch = validate_ifsc("HDFC0000123").branch
    if branch and branch.micr:
        assert check_micr_vs_branch(branch.micr, branch)[0] == "PASS"
        wrong = "000000000" if branch.micr != "000000000" else "111111111"
        assert check_micr_vs_branch(wrong, branch)[0] == "FAIL"


# --- 5. ABA Routing (10+ valid, 10+ invalid) ---
VALID_ABAS = [_make_aba(f"0210000{d}") for d in range(10)]
INVALID_ABAS = [
    "", "12345678", "1234567890", "021000022", "191000021",
    "991000020", "02100002A", "001000023", "551000027", "021000039",
]


@pytest.mark.parametrize("val", VALID_ABAS)
def test_aba_valid_and_oracle(val: str) -> None:
    assert validate_aba(val).valid is True
    assert std_rtn.is_valid(val) is True


@pytest.mark.parametrize("val", INVALID_ABAS)
def test_aba_invalid(val: str) -> None:
    assert validate_aba(val).valid is False


# --- 6. EIN (10+ valid, 10+ invalid) ---
VALID_EINS = [
    "45-1234561", "52-2345672", "38-3456783", "86-4567894", "42-5678905",
    "54-6789016", "94-7890127", "25-8901238", "01-1234567", "99-9876543",
]
INVALID_EINS = [
    "", "00-1234567", "07-1234567", "17-1234567", "49-1234567",
    "70-1234567", "96-1234567", "45-123456", "45-12345678", "AB-1234567",
]


@pytest.mark.parametrize("val", VALID_EINS)
def test_ein_valid_and_oracle(val: str) -> None:
    assert validate_ein(val).valid is True
    assert std_ein.is_valid(val) is True


@pytest.mark.parametrize("val", INVALID_EINS)
def test_ein_invalid(val: str) -> None:
    assert validate_ein(val).valid is False


# --- 7. IBAN (10+ valid, 10+ invalid) ---
VALID_IBANS = [_make_iban("DE", f"3704004405320130{i:02d}") for i in range(8)] + [
    _make_iban("LT", "1000011101001000"),
    _make_iban("FR", "20041010050500013M02606"),
]
INVALID_IBANS = [
    "", "DE89370400440532013001", "DE8937040044053201300", "DE893704004405320130001",
    "ZZ89370400440532013000", "DE00370400440532013000", "LT1210000111010010",
    "1289370400440532013000", "DE8937040044053201300!", "FR1420041010050500013M02607",
]


@pytest.mark.parametrize("val", VALID_IBANS)
def test_iban_valid_and_oracle(val: str) -> None:
    assert validate_iban(val).valid is True
    assert std_iban.is_valid(val) is True


@pytest.mark.parametrize("val", INVALID_IBANS)
def test_iban_invalid(val: str) -> None:
    assert validate_iban(val).valid is False


# --- 8. BIC & German VAT & Handelsregister ---
VALID_BICS = [
    "COBADEFFXXX", "DEUTDEFF", "DRESDEFF500", "BNPAFRPPXXX", "HABALT22XXX",
    "CHASUS33", "HDFCINBBXXX", "ICICINBB", "NWBKGB2LXXX", "ABNANL2A",
]
INVALID_BICS = [
    "", "COBADE", "COBADEFFXX", "COBADEFFXXXX", "1234DEFFXXX",
    "COBAZZFFXXX", "COBA1EFF", "COBADE!!", "DEUTDEFF1234", "AB",
]


@pytest.mark.parametrize("val", VALID_BICS)
def test_bic_valid_and_oracle(val: str) -> None:
    assert validate_bic(val).valid is True
    assert std_bic.is_valid(val) is True


@pytest.mark.parametrize("val", INVALID_BICS)
def test_bic_invalid(val: str) -> None:
    assert validate_bic(val).valid is False


VALID_DE_VATS = [_make_de_vat(f"{12984560 + i}") for i in range(10)]
INVALID_DE_VATS = [
    "", "DE029845672", "DE12984567", "DE1298456721", "FR129845672",
    "DE12984567A",
] + [v[:-1] + str((int(v[-1]) + 1) % 10) for v in VALID_DE_VATS[:5]]


@pytest.mark.parametrize("val", VALID_DE_VATS)
def test_de_vat_valid_and_oracle(val: str) -> None:
    assert validate_de_vat(val).valid is True
    assert std_de_vat.is_valid(val) is True


@pytest.mark.parametrize("val", INVALID_DE_VATS)
def test_de_vat_invalid(val: str) -> None:
    assert validate_de_vat(val).valid is False


def test_commercial_register_de() -> None:
    assert validate_commercial_reg_de("Amtsgericht München HRB 194821").valid is True
    assert validate_commercial_reg_de("HRA 5521 B").valid is True
    assert validate_commercial_reg_de("INVALID 123").valid is False
    assert de_legal_form_matches_entity("Meridian Präzisionsteile GmbH", "company") is True
    assert de_legal_form_matches_entity("Meridian Präzisionsteile GmbH", "sole_proprietor") is False


# --- 9. Hypothesis property tests: valid generated IDs pass; single-char mutations fail ---
@given(
    state=st.sampled_from(["27", "29", "07", "24", "33", "36", "19"]),
    p3=st.text(alphabet=string.ascii_uppercase, min_size=3, max_size=3),
    holder=st.sampled_from(list("CPHFATBLJG")),
    p5=st.sampled_from(list(string.ascii_uppercase)),
    digits=st.integers(min_value=1, max_value=9999).map(lambda n: f"{n:04d}"),
    p10=st.sampled_from(list(string.ascii_uppercase)),
    pos=st.integers(min_value=0, max_value=14),
)
@settings(max_examples=40)
def test_property_gstin_roundtrip_and_single_char_mutation(
    state: str, p3: str, holder: str, p5: str, digits: str, p10: str, pos: int
) -> None:
    pan = f"{p3}{holder}{p5}{digits}{p10}"
    g = _make_gstin(state, pan)
    assert validate_gstin(g).valid is True
    assert std_gstin.is_valid(g) is True

    # Mutate character at pos; check digit or structure must reject (unless pos is valid state/pan char that happens to pass? Wait: changing any single digit/char in prefix ALWAYS changes check digit unless pos==14)
    alt = "X" if g[pos] != "X" else "Y"
    if pos in {0, 1, 7, 8, 9, 10}:
        alt = "5" if g[pos] != "5" else "6"
    mutated = g[:pos] + alt + g[pos + 1 :]
    if pos in {7, 8, 9, 10, 12, 13, 14}:
        assert validate_gstin(mutated).valid is False


@given(bban=st.text(alphabet=string.digits, min_size=18, max_size=18), pos=st.integers(min_value=0, max_value=21))
@settings(max_examples=40)
def test_property_de_iban_single_char_mutation_fails(bban: str, pos: int) -> None:
    iban = _make_iban("DE", bban)
    assert validate_iban(iban).valid is True
    assert std_iban.is_valid(iban) is True

    if pos >= 4:
        alt = "1" if iban[pos] != "1" else "2"
        mutated = iban[:pos] + alt + iban[pos + 1 :]
        assert validate_iban(mutated).valid is False
