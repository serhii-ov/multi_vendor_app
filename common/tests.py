from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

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
