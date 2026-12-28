"""Validating and normalizing contact details, currencies and time zones."""

import re
from zoneinfo import available_timezones

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.utils.translation import gettext_lazy as _

# E.164: leading "+", country code 1-9, total 8..15 digits.
phone_validator = RegexValidator(
    regex=r"^\+[1-9]\d{7,14}$",
    message=_("Phone number must be in E.164 format, e.g. +380501234567."),
)

currency_validator = RegexValidator(
    regex=r"^[A-Z]{3}$",
    message=_("Currency must be a 3-letter ISO 4217 code, e.g. USD."),
)

# Names are put into emails to other people, and mail apps turn even a bare "example.com"
# into a link. Any ending counts, because new ones such as ".app" keep appearing. Not
# matched: "S.p.A.", "St. John", "Studio 2.0".
no_links_validator = RegexValidator(
    regex=r"://|\bwww\.|\w[.\u3002\uff0e\uff61][^\W\d_]{2,}",  # browsers read the other dots as "."
    message=_("Names cannot contain links. If this is not a link, add a space after the dot."),
    code="link",
    inverse_match=True,
    flags=re.IGNORECASE,
)

# ISO 3166-1. Must match COUNTRY_CODES in frontend/src/options.ts.
COUNTRIES = frozenset("""
    AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN
    BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ
    DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL
    GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM
    JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME
    MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP
    NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD
    SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO
    TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW
""".split())

_TIMEZONES = frozenset(available_timezones())


def timezone_validator(value: str) -> None:
    if value not in _TIMEZONES:
        raise ValidationError(_("Unknown time zone: %(value)s"), params={"value": value})


def country_validator(value: str) -> None:
    if value not in COUNTRIES:
        raise ValidationError(_("Unknown country: %(value)s"), params={"value": value})


def normalize_phone(value: str) -> str:
    """Strip spaces, dashes, dots and brackets users commonly type: '+38 (050) 123-45-67'."""
    return re.sub(r"[\s\-().]", "", value or "")


def normalize_email(value: str) -> str:
    return (value or "").strip().lower()
