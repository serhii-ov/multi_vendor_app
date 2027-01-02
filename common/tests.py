import re
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from common.money import CURRENCIES, WITHOUT_CENTS, format_price
from common.validators import no_links_validator


class NoLinksTests(SimpleTestCase):
    def test_links(self):
        for name in (
            "http://1.2.3.4", "HTTPS://localhost", "www.evil", "evil.com", "Pay at EVIL.COM/now",
            "t.co", "a@evil.com", "салон.укр", "evil。com", "evil．com", "shop.xn--p1ai",
        ):
            with self.subTest(name), self.assertRaises(ValidationError):
                no_links_validator(name)

    def test_ordinary_names(self):
        for name in (
            "Anne-Marie", "O'Brien", "Олена", "李", "St. John", "J. R.", "Jr.", "S.p.A.", "d.o.o.",
            "Studio 2.0", "No.1 Salon", "Nails & Co.", "Cut / Color", "Salon: Kyiv", "Wait... what",
        ):
            with self.subTest(name):
                no_links_validator(name)


class MoneyTests(SimpleTestCase):
    def test_format(self):
        for price, currency, text in [
            ("12500", "UAH", "UAH 12,500.00"), ("0.5", "EUR", "EUR 0.50"), ("1500.00", "JPY", "JPY 1,500"),
            ("0.00", "UAH", "Free"), ("99999999.99", "USD", "USD 99,999,999.99"),
        ]:
            self.assertEqual(format_price(Decimal(price), currency), text)

    def test_frontend_has_the_same_currencies(self):
        source = (Path(settings.BASE_DIR) / "frontend/src/options.ts").read_text()
        for name, codes in [("CURRENCY_CODES", CURRENCIES), ("WITHOUT_CENTS", WITHOUT_CENTS)]:
            listed = re.search(rf"{name} = \(([^)]*)\)", source).group(1)
            self.assertEqual(set(re.findall(r"\b[A-Z]{3}\b", listed)), codes)
        self.assertLess(WITHOUT_CENTS, CURRENCIES)
