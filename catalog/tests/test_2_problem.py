"""문제 2 재현 테스트: 골드 회원 금액이 화면마다 다르다. 고치기 전에는 실패하는 것이 정상이다."""

from django.test import TestCase, override_settings

from catalog.tests.factories import make_category, make_product
from catalog.tests.pricing_flow import screen_prices
from harness.problems.p2_member_price import follow_report, source_report


class MemberPriceProblemTest(TestCase):
    def setUp(self):
        self.category = make_category("식빵 · 하드빵", "bread")

    def walnut(self):
        return make_product("호두 깜빠뉴", self.category, price=4350, slug="walnut-campagne")

    def assert_cart_matches(self, price, unit, total):
        product = make_product(f"정가 {price}", self.category, price=price, slug=f"price-{price}")
        seen = screen_prices(self.client, product.slug, quantity=2, tier="gold")
        self.assertEqual(
            (seen["cart_unit"], seen["detail"], seen["cart_total"], seen["order_total"]),
            (unit, unit, total, total),
            f"장바구니 단가 {seen['cart_unit']} · 상세 {seen['detail']} · 합계 {seen['cart_total']} · 주문 {seen['order_total']}",
        )

    # 기능: 장바구니 단가도 상세 화면의 회원가와 같다 (C1) · F-PRICING-005 · T-PRICING-005-REG-001
    # 경우: 골드, 4,350원 2개 → 장바구니 단가 = 상세 3,910원, 장바구니 합계 = 주문 금액 7,820원
    @override_settings(MEMBER_DISCOUNT_RATES={"basic": 0, "gold": 10})
    def test_c1_cart_unit_price_equals_detail_price(self):
        self.assert_cart_matches(4350, "3,910원", "7,820원")

    # 기능: 장바구니 단가도 상세 화면의 회원가와 같다 (C1) · F-PRICING-005 · T-PRICING-005-REG-002
    # 경우: 골드, 4,399원 2개 → 장바구니 단가 = 상세 3,950원, 장바구니 합계 = 주문 금액 7,900원
    @override_settings(MEMBER_DISCOUNT_RATES={"basic": 0, "gold": 10})
    def test_c1_cart_drops_digit_nine(self):
        self.assert_cart_matches(4399, "3,950원", "7,900원")

    # 기능: 할인율 설정만 바꾸면 다섯 화면이 모두 따라간다 (G1) · F-PRICING-006 · T-PRICING-006-REG-001
    # 경우: 할인율 15%로 덮어쓰고 골드, 4,350원 2개 → 목록 · 상세 · 장바구니 · 주문 3,690원, 배너 「골드 회원 15% 할인」
    @override_settings(MEMBER_DISCOUNT_RATES={"basic": 0, "gold": 15})
    def test_g1_all_five_screens_follow_setting(self):
        report = follow_report(screen_prices(self.client, self.walnut().slug, quantity=2, tier="gold"))

        stale = {name: value for name, (follows, value) in report.items() if not follows}
        self.assertEqual(stale, {}, f"설정 반영 화면 {len(report) - len(stale)}/{len(report)}: {stale}")

    # 기능: 할인율은 설정 한 곳에서만 읽고, 화면 코드에 숫자를 적지 않는다 (G2) · F-PRICING-007 · T-PRICING-007-REG-001
    # 경우: 앱 코드(catalog의 py, templates의 html) → 설정 참조 1곳, 하드코딩 0곳
    def test_g2_rate_is_read_once_and_never_hardcoded(self):
        found = source_report()

        message = f"설정 참조 {len(found['setting_reads'])}곳 · 하드코딩 {len(found['literals'])}곳"
        self.assertEqual((len(found["setting_reads"]), found["literals"]), (1, []), message)
