"""Currencies, and prices as people read them."""

from decimal import Decimal

from django.utils.translation import gettext as _

# ISO 4217: those in use, without precious metals and units of account. Must match
# CURRENCY_CODES and WITHOUT_CENTS in frontend/src/options.ts (a test checks it).
CURRENCIES = frozenset("""
    AED AFN ALL AMD AOA ARS AUD AWG AZN BAM BBD BDT BHD BIF BMD BND BOB BRL BSD BTN BWP BYN BZD
    CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS
    GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW
    KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR
    MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR
    SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX
    USD UYU UZS VED VES VND VUV WST XAF XCD XCG XOF XPF YER ZAR ZMW ZWG
""".split())

WITHOUT_CENTS = frozenset("BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX VND VUV XAF XOF XPF".split())


def fits_currency(price: Decimal, currency: str) -> bool:
    """Whether the price can be paid: there is no half a yen."""
    return currency not in WITHOUT_CENTS or price == price.to_integral_value()


def format_price(price: Decimal, currency: str) -> str:
    """ "UAH 12,500.00", as formatPrice() in the frontend."""
    if not price:
        return _("Free")
    return f"{currency} {price:,.{0 if currency in WITHOUT_CENTS else 2}f}"
