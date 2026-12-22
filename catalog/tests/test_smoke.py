"""기존 테스트: 화면이 열리는지만 확인한다. 화면에 나오는 값(재고 합계, 별점 ...)이 맞는지는 보지 않는다."""

from django.test import TestCase

from catalog.tests.factories import make_category, make_product


class SmokeTest(TestCase):
    # 기능: 화면이 열린다 (번호 없음) · F-COMMON-001 · T-COMMON-001-FUNC-001
    # 경우: 홈 · 상품 목록 · 케이크 종류 목록 · 상품 상세 열기 → 모두 200
    def test_pages_open(self):
        cake = make_category("케이크", "cake")
        product = make_product("시험 상품", cake)
        for url in ["/", "/products/", "/products/?category=cake", f"/products/{product.slug}/"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
