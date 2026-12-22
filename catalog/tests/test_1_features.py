"""문제 1 회귀 테스트: 상품 목록에서 지킬 기능(harness/CONTRACT-1.md 「지킬 기능」).

맞다고 볼 값은 업무 규칙(docs/rules-1.md)으로 계산했고, 데이터는 notes/keep-1.md의 정답 데이터셋을 따른다.
"""

from django.test import TestCase

from catalog.models import Review, Stock
from catalog.tests.factories import make_category, make_product, make_store
from catalog.tests.pages import by_name, names, read_rows


class ProductListFeatureTest(TestCase):
    def setUp(self):
        self.cake = make_category("케이크", "cake", display_order=1)
        self.main = make_store("본점")
        self.branch = make_store("강남점")
        self.closed = make_store("수원점", is_open=False)

    def rows(self):
        return read_rows(self.client.get("/products/").content)

    def assert_detail_rating(self, product, rating):
        response = self.client.get(f"/products/{product.slug}/")
        self.assertContains(response, f'<h2>리뷰 <span class="muted">{rating}</span></h2>', html=True)

    # 판매 중인 상품만 목록에 보인다
    def test_r1_only_active_products(self):
        for i in range(1, 6):
            make_product(f"판매 {i}", self.cake)
        make_product("중지 상품", self.cake, is_active=False)

        self.assertEqual(names(self.rows()), ["판매 1", "판매 2", "판매 3", "판매 4", "판매 5"])

    # 종류 순서대로, 같은 종류 안에서는 상품명 가나다순으로 나열한다
    def test_r2_category_order_then_name(self):
        bread = make_category("식빵", "bread", display_order=2)
        make_product("우유 식빵", bread)
        make_product("호두 롤", self.cake)
        make_product("가염 식빵", bread)
        make_product("녹차 롤", self.cake)
        # 가장 나중에 등록했지만 표시 순서는 맨 앞인 종류(이름은 가나다순으로 맨 뒤)
        cookie = make_category("쿠키", "cookie", display_order=0)
        make_product("황치즈 쿠키", cookie)

        self.assertEqual(names(self.rows()), ["황치즈 쿠키", "녹차 롤", "호두 롤", "가염 식빵", "우유 식빵"])

    # 주요 재료는 가나다순 3개까지 보이고, 더 있으면 「외 N개」로 줄인다
    def test_r3_three_ingredients_all_shown_in_name_order(self):
        make_product("셋", self.cake, ingredients=["호두", "버터", "밀가루"])

        self.assertEqual(by_name(self.rows())["셋"]["ingredients"], "밀가루, 버터, 호두")

    # 주요 재료는 가나다순 3개까지 보이고, 더 있으면 「외 N개」로 줄인다
    def test_r3_fourth_ingredient_is_summarized(self):
        make_product("넷", self.cake, ingredients=["호두", "버터", "밀가루", "달걀"])

        self.assertEqual(by_name(self.rows())["넷"]["ingredients"], "달걀, 밀가루, 버터 외 1개")

    # 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다
    def test_r4_zero_stock_is_sold_out_and_one_is_counted(self):
        make_product("영", self.cake, stocks=[(self.main, 0)])
        make_product("하나", self.cake, stocks=[(self.main, 1)])

        rows = by_name(self.rows())
        self.assertEqual(rows["영"]["stock"], "품절")
        self.assertEqual(rows["하나"]["stock"], "1개")

    # 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다
    def test_r4_closed_store_is_excluded(self):
        # 리뷰도 함께 둔다: 재고와 리뷰를 한 번에 합치다 합계가 부풀는 실수까지 드러난다
        make_product("합산", self.cake, stocks=[(self.main, 3), (self.branch, 4), (self.closed, 10)], reviews=[4, 5])
        make_product("휴업만", self.cake, stocks=[(self.closed, 5)])

        rows = by_name(self.rows())
        self.assertEqual(rows["합산"]["stock"], "7개")
        self.assertEqual(rows["휴업만"]["stock"], "품절")

    # 별점은 숨김 리뷰를 뺀 평균과 리뷰 수로 보이고, 없으면 「리뷰 없음」이다
    def test_r5_rating_excludes_hidden_and_rounds_half_up(self):
        make_product("네 건", self.cake, reviews=[4, 4, 5, 4, (1, True)])
        make_product("한 건", self.cake, reviews=[5])
        make_product("없음", self.cake)

        rows = by_name(self.rows())
        self.assertEqual(rows["네 건"]["rating"], "4.3 (4)")
        self.assertEqual(rows["한 건"]["rating"], "5.0 (1)")
        self.assertEqual(rows["없음"]["rating"], "리뷰 없음")

    # 별점은 숨김 리뷰를 뺀 평균과 리뷰 수로 보이고, 없으면 「리뷰 없음」이다
    def test_r5_below_half_rounds_down_and_hidden_only_is_no_review(self):
        make_product("사점이사", self.cake, reviews=[4] * 19 + [5] * 6)  # 106 / 25 = 4.24
        make_product("숨김만", self.cake, reviews=[(1, True)])

        rows = by_name(self.rows())
        self.assertEqual(rows["사점이사"]["rating"], "4.2 (25)")
        self.assertEqual(rows["숨김만"]["rating"], "리뷰 없음")

    # 상품명을 누르면 그 상품의 상세 화면으로 간다
    def test_r6_name_links_to_detail(self):
        make_product("연결 상품", self.cake, slug="cake-001")

        href = by_name(self.rows())["연결 상품"]["href"]
        self.assertEqual(href, "/products/cake-001/")
        self.assertContains(self.client.get(href), "연결 상품")

    # 재고 · 리뷰를 바꾸면 다음 요청에 바로 보인다
    def test_r7_changes_show_on_next_request(self):
        product = make_product("변경", self.cake, stocks=[(self.main, 3), (self.branch, 4)], reviews=[4])
        before = by_name(self.rows())["변경"]
        self.assertEqual((before["stock"], before["rating"]), ("7개", "4.0 (1)"))

        Stock.objects.filter(product=product, store=self.main).update(quantity=8)
        Review.objects.create(product=product, rating=5)

        after = by_name(self.rows())["변경"]
        self.assertEqual((after["stock"], after["rating"]), ("12개", "4.5 (2)"))

    # 상품 상세의 별점도 목록과 같게 보인다
    def test_r8_detail_rating_matches_list(self):
        rated = make_product("네 건", self.cake, reviews=[4, 4, 5, 4, (1, True)])
        unrated = make_product("없음", self.cake)
        below = make_product("사점이사", self.cake, reviews=[4] * 19 + [5] * 6)
        hidden_only = make_product("숨김만", self.cake, reviews=[(1, True)])

        rows = by_name(self.rows())
        cases = ((rated, "4.3 (4)"), (unrated, "리뷰 없음"), (below, "4.2 (25)"), (hidden_only, "리뷰 없음"))
        for product, rating in cases:
            with self.subTest(product=product.name):
                self.assertEqual(rows[product.name]["rating"], rating)
                self.assert_detail_rating(product, rating)

    # 각 상품에 종류 이름이 보인다
    def test_r9_each_row_shows_its_category(self):
        bread = make_category("식빵", "bread", display_order=2)
        make_product("호두 롤", self.cake)
        make_product("우유 식빵", bread)

        rows = by_name(self.rows())
        self.assertEqual(rows["호두 롤"]["category"], "케이크")
        self.assertEqual(rows["우유 식빵"]["category"], "식빵")

    # 제목에 보이는 상품 개수가 목록의 줄 수와 같다
    def test_r10_title_count_matches_rows(self):
        def assert_count(count):
            response = self.client.get("/products/")
            self.assertContains(response, f'<span class="muted" id="row-count">{count}개</span>', html=True)
            self.assertEqual(len(read_rows(response.content)), count, f"제목 {count}개와 목록의 줄 수가 다르다")

        make_product("중지 상품", self.cake, is_active=False)
        assert_count(0)
        make_product("판매 상품", self.cake)
        assert_count(1)

    # 종류를 고르면 그 종류의 판매 중인 상품만 보인다
    def test_r11_category_filter(self):
        bread = make_category("식빵", "bread", display_order=2)
        make_category("쿠키", "cookie", display_order=3)
        make_product("호두 롤", self.cake)
        make_product("우유 식빵", bread)
        make_product("중지 식빵", bread, is_active=False)

        def filtered(slug):
            return names(read_rows(self.client.get(f"/products/?category={slug}").content))

        self.assertEqual(filtered("bread"), ["우유 식빵"])
        self.assertEqual(filtered("cookie"), [])
