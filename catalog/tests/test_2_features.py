"""문제 2 회귀 테스트: 회원가에서 지킬 기능(harness/CONTRACT-2.md 「지킬 기능」).

맞다고 볼 금액은 업무 규칙(docs/rules-2.md)으로 계산했고, 데이터는 notes/keep-2.md의 정답 데이터셋에 경계 값을 더했다.
지금 틀린 장바구니 단가(정가 × 90 ÷ 100의 일의 자리가 5 이상인 상품)는 재현 테스트(test_2_problem.py)가 맡는다.
"""

from django.test import TestCase, override_settings

from catalog.models import Order
from catalog.tests.factories import make_category, make_product, make_store
from catalog.tests.pages import by_name, read_rows
from catalog.tests.pricing_flow import _rows, _text, screen_prices, set_tier

SCREEN_KEYS = ("list", "detail", "cart_unit", "order_unit")


# 실제 설정값은 운영팀이 바꾼다. 아래 금액은 골드 10%일 때의 값이라 테스트 안에서 고정한다.
@override_settings(MEMBER_DISCOUNT_RATES={"basic": 0, "gold": 10})
class MemberPriceFeatureTest(TestCase):
    def setUp(self):
        self.category = make_category("식빵", "bread")

    def product(self, price, slug=None, **kwargs):
        slug = slug or f"price-{price}"
        return make_product(f"정가 {price}", self.category, price=price, slug=slug, **kwargs)

    def page(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.content.decode("utf-8")

    def cart_lines(self, html):
        return {row["slug"]: (row["unit_price"], row["quantity"], row["line_total"]) for row in _rows(html, "data-line")}

    def put_in_cart(self, tier, items):
        set_tier(self.client, tier)
        self.client.post("/cart/clear/")
        for product, quantity in items:
            self.client.post(f"/cart/add/{product.slug}/", {"quantity": quantity})

    def assert_cart_and_order(self, lines, total):
        cart = self.page("/cart/")
        self.assertEqual(self.cart_lines(cart), lines)
        self.assertEqual(_text(cart, "cart-total"), total)
        ordered = self.client.post("/order/", follow=True).content.decode("utf-8")
        self.assertEqual(self.cart_lines(ordered), lines)
        self.assertEqual(_text(ordered, "order-total"), total)

    # 기능: 일반 등급에는 모든 화면에서 정가가 보인다 (P1) · F-PRICING-001 · T-PRICING-001-FUNC-001
    # 경우: 일반 등급, 정가 4,350원 / 4,355원 2개 → 목록 · 상세 · 장바구니 · 주문 모두 정가, 합계 8,700원 / 8,710원, 회원가 칸 없음
    def test_p1_basic_sees_list_price_on_every_screen(self):
        for price, unit, total in ((4350, "4,350원", "8,700원"), (4355, "4,355원", "8,710원")):
            with self.subTest(price=price):
                product = self.product(price)
                seen = screen_prices(self.client, product.slug, quantity=2, tier="basic")
                self.assertEqual({key: seen[key] for key in SCREEN_KEYS}, dict.fromkeys(SCREEN_KEYS, unit))
                self.assertEqual((seen["cart_line"], seen["cart_total"], seen["order_total"]), (total, total, total))
                self.assertNotIn('data-col="member_price"', self.page("/products/"))
                self.assertNotIn('id="member-price"', self.page(f"/products/{product.slug}/"))

    # 기능: 일반 등급에는 모든 화면에서 정가가 보인다 (P1) · F-PRICING-001 · T-PRICING-001-FUNC-002
    # 경우: 정가 4,350원 상품을 골드 등급으로 보다가 일반 등급으로 → 목록 · 상세 3,910원 다음 4,350원
    def test_p1_switching_back_to_basic_restores_list_price(self):
        product = self.product(4350)
        for tier, shown in (("gold", "3,910원"), ("basic", "4,350원")):
            with self.subTest(tier=tier):
                seen = screen_prices(self.client, product.slug, quantity=1, tier=tier)
                self.assertEqual((seen["list"], seen["detail"]), (shown, shown))

    # 기능: 골드 회원가는 정가에서 할인율만큼 깎고 10원 미만을 버린 값이다 (P2) · F-PRICING-002 · T-PRICING-002-FUNC-001
    # 경우: 골드, 정가 4,350원 / 4,399원 2개 → 목록 · 상세 · 주문 3,910원 / 3,950원, 주문 금액 7,820원 / 7,900원
    def test_p2_gold_price_is_floored_on_list_detail_order(self):
        for price, unit, total in ((4350, "3,910원", "7,820원"), (4399, "3,950원", "7,900원")):
            with self.subTest(price=price):
                seen = screen_prices(self.client, self.product(price).slug, quantity=2, tier="gold")
                self.assertEqual((seen["list"], seen["detail"], seen["order_unit"]), (unit, unit, unit))
                self.assertEqual(seen["order_total"], total)

    # 기능: 골드 회원가는 정가에서 할인율만큼 깎고 10원 미만을 버린 값이다 (P2) · F-PRICING-002 · T-PRICING-002-FUNC-002
    # 경우: 골드, 정가 4,400원 / 5,000원 / 2,990원 2개 → 목록 · 상세 · 장바구니 · 주문 3,960원 / 4,500원 / 2,690원
    def test_p2_gold_price_is_same_on_all_screens(self):
        cases = ((4400, "3,960원", "7,920원"), (5000, "4,500원", "9,000원"), (2990, "2,690원", "5,380원"))
        for price, unit, total in cases:
            with self.subTest(price=price):
                seen = screen_prices(self.client, self.product(price).slug, quantity=2, tier="gold")
                self.assertEqual({key: seen[key] for key in SCREEN_KEYS}, dict.fromkeys(SCREEN_KEYS, unit))
                self.assertEqual((seen["cart_total"], seen["order_total"]), (total, total))

    # 기능: 골드 회원가는 정가에서 할인율만큼 깎고 10원 미만을 버린 값이다 (P2) · F-PRICING-002 · T-PRICING-002-FUNC-003
    # 경우: 골드, 재료 2개 · 영업 3개 + 휴업 10개 · 리뷰 4점 + 숨김 1점인 5,000원 상품 상세 → 회원가 4,500원, 「밀가루, 버터」, 「본점: 3개」, 「4.0 (1)」
    def test_p2_detail_keeps_ingredients_stock_and_rating(self):
        product = self.product(
            5000,
            ingredients=["버터", "밀가루"],
            stocks=[(make_store("본점"), 3), (make_store("수원점", is_open=False), 10)],
            reviews=[4, (1, True)],
        )
        set_tier(self.client, "gold")
        html = self.page(f"/products/{product.slug}/")

        self.assertEqual(_text(html, "member-price"), "4,500원")
        self.assertIn("재료: 밀가루, 버터", html)
        self.assertIn("본점: 3개", html)
        self.assertNotIn("수원점", html)
        self.assertInHTML('<h2>리뷰 <span class="muted">4.0 (1)</span></h2>', html)

    # 기능: 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다 (P3) · F-PRICING-003 · T-PRICING-003-FUNC-001
    # 경우: 골드, 5,000원 3개 + 2,990원 2개 → 줄 13,500원 · 5,380원, 합계와 주문 금액 18,880원
    def test_p3_gold_lines_and_total(self):
        first, second = self.product(5000), self.product(2990)
        self.put_in_cart("gold", [(first, 3), (second, 2)])

        self.assert_cart_and_order(
            {first.slug: ("4,500원", "3", "13,500원"), second.slug: ("2,690원", "2", "5,380원")}, "18,880원"
        )

    # 기능: 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다 (P3) · F-PRICING-003 · T-PRICING-003-FUNC-002
    # 경우: 일반, 4,355원 3개 + 2,990원 1개 → 줄 13,065원 · 2,990원, 합계와 주문 금액 16,055원
    def test_p3_basic_lines_and_total(self):
        first, second = self.product(4355), self.product(2990)
        self.put_in_cart("basic", [(first, 3), (second, 1)])

        self.assert_cart_and_order(
            {first.slug: ("4,355원", "3", "13,065원"), second.slug: ("2,990원", "1", "2,990원")}, "16,055원"
        )

    # 기능: 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다 (P3) · F-PRICING-003 · T-PRICING-003-INT-001
    # 경우: 골드, 5,000원 3개 주문 후 정가를 6,000원으로 변경 → 골드 등급과 13,500원 저장, 장바구니 0개, 주문 완료는 13,500원 그대로
    def test_p3_order_is_saved_and_cart_is_emptied(self):
        product = self.product(5000)
        self.put_in_cart("gold", [(product, 3)])
        response = self.client.post("/order/")

        order = Order.objects.get()
        self.assertEqual((order.tier, order.total), ("gold", 13500))
        self.assertEqual(
            list(order.lines.values_list("product_id", "quantity", "unit_price", "line_total")),
            [(product.pk, 3, 4500, 13500)],
        )
        cart = self.page("/cart/")
        self.assertIn("장바구니가 비어 있습니다.", cart)
        self.assertIn("장바구니 (0)", cart)

        product.price = 6000
        product.save()
        self.assertEqual(_text(self.page(response.url), "order-total"), "13,500원")

    def every_screen(self, product):
        """머리글을 쓰는 화면마다 (경로, HTML). 주문 완료를 보려고 주문을 하나 만든다."""
        for path in ("/", "/products/", f"/products/{product.slug}/", "/reservations/new/"):
            yield path, self.page(path)
        self.client.post(f"/cart/add/{product.slug}/", {"quantity": 1})
        yield "/cart/", self.page("/cart/")
        done = self.client.post("/order/", follow=True)
        self.assertEqual(done.status_code, 200)
        yield "주문 완료", done.content.decode("utf-8")

    # 기능: 헤더 배너의 할인율은 실제로 적용하는 할인율과 같다 (P4) · F-PRICING-004 · T-PRICING-004-FUNC-001
    # 경우: 할인율 10%, 골드 / 일반 → 모든 화면에 「골드 회원 10% 할인」(4,350원 상품은 3,910원) / 배너 없음
    def test_p4_banner_matches_applied_rate(self):
        product = self.product(4350)
        set_tier(self.client, "gold")
        self.assertEqual(by_name(read_rows(self.page("/products/")))[product.name]["member_price"], "3,910원")
        for path, html in self.every_screen(product):
            with self.subTest(tier="gold", path=path):
                self.assertEqual(_text(html, "member-banner"), "골드 회원 10% 할인")

        set_tier(self.client, "basic")
        for path, html in self.every_screen(product):
            with self.subTest(tier="basic", path=path):
                self.assertNotIn('id="member-banner"', html)

    # 기능: 헤더 배너의 할인율은 실제로 적용하는 할인율과 같다 (P4) · F-PRICING-004 · T-PRICING-004-FUNC-002
    # 경우: 머리글에서 골드 선택 / 일반 선택 → 모든 화면이 열리고 고른 등급이 선택돼 있다
    def test_p4_tier_select_works_on_every_screen(self):
        product = self.product(4350)
        for tier, label in (("gold", "골드"), ("basic", "일반")):
            set_tier(self.client, tier)
            for path, html in self.every_screen(product):
                with self.subTest(tier=tier, path=path):
                    self.assertInHTML(f'<option value="{tier}" selected>{label}</option>', html)
