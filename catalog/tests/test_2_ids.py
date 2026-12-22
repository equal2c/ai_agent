"""ID 검사: 상품 목록 · 회원가 · 공통 영역. 검사 내용은 catalog/tests/ids.py에 있다."""

from django.test import SimpleTestCase

from catalog.tests import ids

DOMAINS = ("CATALOG", "PRICING", "COMMON")


class CatalogPricingIdTest(SimpleTestCase):
    def assert_no_errors(self, errors):
        self.assertEqual(errors, [], "\n" + "\n".join(errors))

    # ID 형식이 「ID 규칙」과 같다
    def test_id_format(self):
        self.assert_no_errors(ids.format_errors(ids.load(), DOMAINS))

    # 기능 ID · 테스트 ID가 중복되지 않는다
    def test_id_unique(self):
        self.assert_no_errors(ids.duplicate_errors(ids.load(), DOMAINS))

    # 매핑 · 테스트 주석 · 실제 테스트가 어긋나지 않는다
    def test_id_links(self):
        self.assert_no_errors(ids.link_errors(ids.load(), DOMAINS))
