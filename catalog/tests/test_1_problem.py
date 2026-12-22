"""문제 1 재현 테스트: 상품이 늘면 목록의 쿼리 수도 는다. 고치기 전에는 실패하는 것이 정상이다."""

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from catalog.tests.factories import make_category, make_products, make_store
from catalog.tests.pages import read_rows


class ProductListQueryCountTest(TestCase):
    def count_queries(self, expected_rows):
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get("/products/")
        self.assertEqual(len(read_rows(response.content)), expected_rows)
        return len(captured.captured_queries)

    # 목록을 여는 쿼리 수가 상품 수와 무관하다
    def test_g1_query_count_does_not_grow_with_products(self):
        category = make_category("케이크", "cake")
        stores = [make_store(), make_store(), make_store(is_open=False)]
        make_products(5, category, stores)
        small = self.count_queries(5)
        make_products(20, category, stores)
        large = self.count_queries(25)

        message = f"상품 5개 → 쿼리 {small}개, 상품 25개 → 쿼리 {large}개({large - small}개 증가)"
        self.assertEqual(large, small, message)
        self.assertLessEqual(large, 8, message)
