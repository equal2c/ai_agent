"""문제 3 회귀 테스트: 픽업 예약에서 지킬 기능(harness/CONTRACT-3.md 「지킬 기능」).

맞다고 볼 결과는 업무 규칙(docs/rules-3.md)으로 정했다.
지금 = 2026-12-01(화) 14:00, 본점 08:00~20:00 월요일 휴무, 호두 깜빠뉴 본점 하루 한도 12개.
픽업 날짜는 화~토로 잡는다(월 · 일의 휴무 판단은 재현 테스트가 맡는다). 다른 요일을 쓰는 곳은 그 안내보다 앞선 규칙에 걸리는 경우뿐이다.
subTest 한 행이 끝나면 그 행에서 저장한 예약을 되돌려, 행끼리 예약이 섞이지 않는다.
"""

import re
from contextlib import contextmanager
from types import SimpleNamespace

from django.db import transaction
from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity, Reservation
from reservations.tests.flow import at, frozen_now, make_pickup_store, reserve, saved_counts

DONE = "예약 완료: 확인 번호 P#####"  # shown()이 확인 번호 다섯 자리를 가린 문구
MSG_HOURS = "픽업 시각은 08:00~19:30 사이여야 합니다."
MSG_LEAD = "픽업은 지금부터 2시간 뒤부터 예약할 수 있습니다."
MSG_DAYS = "픽업은 오늘부터 7일 이내로만 예약할 수 있습니다."
MSG_QUANTITY = "한 번에 1~10개까지 예약할 수 있습니다."


def msg_over(left):
    return f"선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 {left}개)."


def shown(result):
    """화면의 결과 문구. 확인 번호는 저장 순서에 따라 달라지므로 자릿수만 본다."""
    return re.sub(r"P\d{5}$", "P#####", result["message"])


@contextmanager
def fresh_rows():
    """subTest 한 행에서 저장한 것을 행이 끝나면 되돌린다."""
    with transaction.atomic():
        yield
        transaction.set_rollback(True)


def status_rows(client):
    """「예약 현황」 표의 행: (픽업 날짜, 매장, 상품, 예약 합계, 하루 한도, 상태)."""
    html = client.get("/reservations/new/").content.decode("utf-8")
    table = re.search(r'id="reservation-status">(.*?)</table>', html, flags=re.S).group(1)
    rows = []
    for row in re.findall(r"<tr>(.*?)</tr>", table, flags=re.S):
        cells = {
            key: re.sub(r"<[^>]+>", "", value).strip()
            for key, value in re.findall(r'data-col="(\w+)">(.*?)</td>', row, flags=re.S)
        }
        if cells:
            rows.append(tuple(cells[key] for key in ("date", "store", "product", "total", "limit", "state")))
    return rows


MAIN_STORE = "본점 (08:00~20:00, 월요일 휴무)"  # 「예약 현황」의 매장 칸


def reserve_and_screen(client, *args):
    """제공 도구 reserve를 그대로 부르고, 결과와 함께 그때 받은 화면(HTML)도 돌려준다."""
    pages = []

    def post(*post_args):
        pages.append(client.post(*post_args))
        return pages[-1]

    result = reserve(SimpleNamespace(post=post), *args)
    return result, pages[-1].content.decode("utf-8")


class PickupFeatureTest(TestCase):
    def setUp(self):
        clock = frozen_now("2026-12-01 14:00")
        clock.__enter__()
        self.addCleanup(clock.__exit__, None, None, None)
        self.category = make_category("식빵·하드빵", "bread")
        self.walnut = make_product("호두 깜빠뉴", self.category, slug="walnut-campagne")
        self.store = make_pickup_store("본점", opens=8, closes=20, closed_weekday=0)
        DailyCapacity.objects.create(store=self.store, product=self.walnut, daily_limit=12)

    # 기능: 규칙을 모두 지킨 예약은 받고, 예약 1건과 매장 알림 1건을 저장한다 (OK) · F-PICKUP-001 · T-PICKUP-001-FUNC-001
    # 경우: 12-02(수) 11:00 2개 → 예약 완료와 확인 번호, 완료 화면 「픽업: 2026-12-02 11:00」, 예약 1건 · 알림 1건, 예약 현황 12-02 합계 2개 / 한도 12개 정상
    def test_ok_valid_reservation_saves_reservation_and_notification(self):
        for day, time, quantity, status in (  # Given
            ("2026-12-02", "11:00", 2, ("12-02(수)", MAIN_STORE, "호두 깜빠뉴", "2개", "12개", "정상")),
        ):
            with self.subTest(day=day, time=time, quantity=quantity), fresh_rows():
                result, page = reserve_and_screen(self.client, self.store, "walnut-campagne", quantity, day, time)  # When
                self.assertEqual(shown(result), DONE)  # Then
                self.assertIn(f"<p>픽업: {day} {time}</p>", page)
                self.assertEqual(saved_counts(), {"reservations": 1, "notifications": 1})
                self.assertEqual(status_rows(self.client), [status])

    # 기능: 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다 (RP2) · F-PICKUP-002 · T-PICKUP-002-FUNC-001
    # 경우: 12-02(수) 19:30 / 19:31 → 예약 완료 / 「픽업 시각은 08:00~19:30 사이여야 합니다.」
    def test_rp2_last_pickup_is_thirty_minutes_before_closing(self):
        for time, expected, saved in (  # Given
            ("19:30", DONE, 1),
            ("19:31", MSG_HOURS, 0),
        ):
            with self.subTest(time=time), fresh_rows():
                result = reserve(self.client, self.store, "walnut-campagne", 1, "2026-12-02", time)  # When
                self.assertEqual(shown(result), expected)  # Then
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다 (RP2) · F-PICKUP-002 · T-PICKUP-002-FUNC-002
    # 경우: 12-02(수) 08:00 / 07:59 → 예약 완료 / 「픽업 시각은 08:00~19:30 사이여야 합니다.」
    def test_rp2_first_pickup_is_opening_time(self):
        for time, expected, saved in (  # Given
            ("08:00", DONE, 1),
            ("07:59", MSG_HOURS, 0),
        ):
            with self.subTest(time=time), fresh_rows():
                result = reserve(self.client, self.store, "walnut-campagne", 1, "2026-12-02", time)  # When
                self.assertEqual(shown(result), expected)  # Then
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 픽업은 지금부터 2시간 뒤부터 받는다 (RP3) · F-PICKUP-003 · T-PICKUP-003-FUNC-001
    # 경우: 지금 14:00에 오늘 16:00 / 15:59 → 예약 완료 / 「픽업은 지금부터 2시간 뒤부터 예약할 수 있습니다.」
    def test_rp3_two_hours_lead_time(self):
        for time, expected, saved in (  # Given
            ("16:00", DONE, 1),
            ("15:59", MSG_LEAD, 0),
        ):
            with self.subTest(time=time), fresh_rows():
                result = reserve(self.client, self.store, "walnut-campagne", 1, "2026-12-01", time)  # When
                self.assertEqual(shown(result), expected)  # Then
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 픽업 날짜는 오늘부터 7일 이내만 받는다 (RP4) · F-PICKUP-004 · T-PICKUP-004-FUNC-001
    # 경우: 12-08(화, 7일째) / 12-09(수, 8일째) → 예약 완료 / 「픽업은 오늘부터 7일 이내로만 예약할 수 있습니다.」
    def test_rp4_seventh_day_is_last_pickup_date(self):
        for day, expected, saved in (  # Given
            ("2026-12-08", DONE, 1),
            ("2026-12-09", MSG_DAYS, 0),
        ):
            with self.subTest(day=day), fresh_rows():
                result = reserve(self.client, self.store, "walnut-campagne", 1, day, "11:00")  # When
                self.assertEqual(shown(result), expected)  # Then
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 픽업 날짜는 오늘부터 7일 이내만 받는다 (RP4) · F-PICKUP-004 · T-PICKUP-004-FUNC-002
    # 경우: 오늘 12-01(화) / 어제 11-30의 16:00 → 예약 완료 / 「픽업은 오늘부터 7일 이내로만 예약할 수 있습니다.」
    def test_rp4_today_is_accepted_and_yesterday_is_not(self):
        for day, expected, saved in (  # Given
            ("2026-12-01", DONE, 1),
            ("2026-11-30", MSG_DAYS, 0),
        ):
            with self.subTest(day=day), fresh_rows():
                result = reserve(self.client, self.store, "walnut-campagne", 1, day, "16:00")  # When
                self.assertEqual(shown(result), expected)  # Then
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 한 번에 1~10개만 받는다 (RP5) · F-PICKUP-005 · T-PICKUP-005-FUNC-001
    # 경우: 10개 / 11개 → 예약 완료 / 「한 번에 1~10개까지 예약할 수 있습니다.」
    def test_rp5_ten_is_the_most_per_reservation(self):
        for quantity, expected, saved in (  # Given
            (10, DONE, 1),
            (11, MSG_QUANTITY, 0),
        ):
            with self.subTest(quantity=quantity), fresh_rows():
                result = reserve(self.client, self.store, "walnut-campagne", quantity, "2026-12-02", "11:00")  # When
                self.assertEqual(shown(result), expected)  # Then
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 한 번에 1~10개만 받는다 (RP5) · F-PICKUP-005 · T-PICKUP-005-FUNC-002
    # 경우: 1개 / 0개 → 예약 완료 / 「한 번에 1~10개까지 예약할 수 있습니다.」
    def test_rp5_one_is_the_least_per_reservation(self):
        for quantity, expected, saved in (  # Given
            (1, DONE, 1),
            (0, MSG_QUANTITY, 0),
        ):
            with self.subTest(quantity=quantity), fresh_rows():
                result = reserve(self.client, self.store, "walnut-campagne", quantity, "2026-12-02", "11:00")  # When
                self.assertEqual(shown(result), expected)  # Then
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다 (RP6) · F-PICKUP-006 · T-PICKUP-006-FUNC-001
    # 경우: 한도 12개, 12-02 12:00에 10개가 있을 때 같은 시각 3개 / 2개 / 그 뒤 1개 → 「남은 수량 2개」 거절 / 예약 완료 / 「남은 수량 0개」 거절
    def test_rp6_same_time_over_daily_limit_shows_remaining(self):
        for prior, quantity, expected, saved in (  # Given
            ((10,), 3, msg_over(2), 1),
            ((10,), 2, DONE, 2),
            ((10, 2), 1, msg_over(0), 2),
        ):
            with self.subTest(prior=prior, quantity=quantity), fresh_rows():
                for before in prior:
                    reserve(self.client, self.store, "walnut-campagne", before, "2026-12-02", "12:00")
                result = reserve(self.client, self.store, "walnut-campagne", quantity, "2026-12-02", "12:00")  # When
                self.assertEqual(shown(result), expected)  # Then
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다 (RP6) · F-PICKUP-006 · T-PICKUP-006-FUNC-002
    # 경우: 다른 날 · 다른 매장 · 다른 상품에 10개씩 있을 때 12-02 본점 호두 깜빠뉴 10개, 이어서 2개 → 둘 다 예약 완료
    def test_rp6_other_day_store_and_product_are_not_counted(self):
        branch = make_pickup_store("강남점", opens=8, closes=20, closed_weekday=6)  # Given
        make_product("우유 식빵", self.category, slug="milk-bread")
        reserve(self.client, self.store, "walnut-campagne", 10, "2026-12-03", "12:00")
        reserve(self.client, branch, "walnut-campagne", 10, "2026-12-02", "12:00")
        reserve(self.client, self.store, "milk-bread", 10, "2026-12-02", "12:00")
        for prior, quantity, saved in (
            ((), 10, 4),
            ((10,), 2, 5),
        ):
            with self.subTest(prior=prior, quantity=quantity), fresh_rows():
                for before in prior:
                    reserve(self.client, self.store, "walnut-campagne", before, "2026-12-02", "12:00")
                result = reserve(self.client, self.store, "walnut-campagne", quantity, "2026-12-02", "12:00")  # When
                self.assertEqual(shown(result), DONE)  # Then
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다 (RP6) · F-PICKUP-006 · T-PICKUP-006-FUNC-003
    # 경우: 한도를 정하지 않은 상품(20개)에 10개 + 10개, 이어서 1개 → 예약 완료 2건 뒤 「남은 수량 0개」 거절
    def test_rp6_default_daily_limit_is_twenty(self):
        make_product("우유 식빵", self.category, slug="milk-bread")  # Given
        for prior, quantity, expected, saved in (
            ((), 10, DONE, 1),
            ((10,), 10, DONE, 2),
            ((10, 10), 1, msg_over(0), 2),
        ):
            with self.subTest(prior=prior, quantity=quantity), fresh_rows():
                for before in prior:
                    reserve(self.client, self.store, "milk-bread", before, "2026-12-02", "12:00")
                result = reserve(self.client, self.store, "milk-bread", quantity, "2026-12-02", "12:00")  # When
                self.assertEqual(shown(result), expected)  # Then
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다 (PRIO) · F-PICKUP-007 · T-PICKUP-007-FUNC-001
    # 경우: 11개 + 8일 뒤 21:00 / 11개 + 월요일 21:00 → 둘 다 「한 번에 1~10개까지 예약할 수 있습니다.」
    def test_prio_quantity_comes_first(self):
        for day in (  # Given
            "2026-12-09",
            "2026-12-07",
        ):
            with self.subTest(day=day), fresh_rows():
                result = reserve(self.client, self.store, "walnut-campagne", 11, day, "21:00")  # When
                self.assertEqual(shown(result), MSG_QUANTITY)  # Then
                self.assertEqual(saved_counts(), {"reservations": 0, "notifications": 0})

    # 기능: 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다 (PRIO) · F-PICKUP-007 · T-PICKUP-007-FUNC-002
    # 경우: 8일 뒤 21:00 / 8일 넘은 월요일(12-14) 21:00 → 둘 다 「픽업은 오늘부터 7일 이내로만 예약할 수 있습니다.」
    def test_prio_date_range_comes_before_closed_day_and_hours(self):
        for day in (  # Given
            "2026-12-09",
            "2026-12-14",
        ):
            with self.subTest(day=day), fresh_rows():
                result = reserve(self.client, self.store, "walnut-campagne", 1, day, "21:00")  # When
                self.assertEqual(shown(result), MSG_DAYS)  # Then
                self.assertEqual(saved_counts(), {"reservations": 0, "notifications": 0})

    # 기능: 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다 (PRIO) · F-PICKUP-007 · T-PICKUP-007-FUNC-003
    # 경우: 오늘 07:00(영업 전 · 2시간 안) / 한도가 찬 오늘 15:00(2시간 안 · 한도 초과) → 영업시간 안내 / 2시간 안내
    def test_prio_hours_then_lead_time_then_limit(self):
        for time, full, expected in (  # Given
            ("07:00", 0, MSG_HOURS),
            ("15:00", 12, MSG_LEAD),
        ):
            with self.subTest(time=time), fresh_rows():
                if full:  # 2시간 안의 예약은 화면으로 넣을 수 없어 저장해 둔다
                    Reservation.objects.create(store=self.store, product=self.walnut, quantity=full,
                                               pickup_at=at(f"2026-12-01 {time}"), created_at=at("2026-12-01 10:00"))
                result = reserve(self.client, self.store, "walnut-campagne", 1, "2026-12-01", time)  # When
                self.assertEqual(shown(result), expected)  # Then
                self.assertEqual(saved_counts(), {"reservations": 1 if full else 0, "notifications": 0})

    # 기능: 「예약 현황」 표에 날짜 · 매장 · 상품별 합계와 한도, 상태가 보인다 (N1) · F-PICKUP-010 · T-PICKUP-010-FUNC-001
    # 경우: 예약 없음 / 12-02 08:00 10개 + 11:00 2개 / 10개 + 3개 / 날짜 · 매장 · 상품이 다른 예약 → 행 없음 / 합계 12개(한도 12개) 「정상」 / 합계 13개(한도 12개) 「한도 초과」 / 날짜 · 매장 · 상품마다 다른 행(한도를 안 정하면 20개)
    def test_n1_status_table_shows_totals_limit_and_state(self):
        branch = make_pickup_store("강남점", opens=9, closes=21, closed_weekday=6)  # Given
        milk = make_product("우유 식빵", self.category, slug="milk-bread")
        main, walnut = self.store, self.walnut
        for case, saved, expected in (
            ("예약 없음", (), []),
            ("한도를 딱 채움", ((main, walnut, "12-02 08:00", 10), (main, walnut, "12-02 11:00", 2)),
             [("12-02(수)", MAIN_STORE, "호두 깜빠뉴", "12개", "12개", "정상")]),
            ("한도를 하나 넘음", ((main, walnut, "12-02 11:00", 10), (main, walnut, "12-02 12:00", 3)),
             [("12-02(수)", MAIN_STORE, "호두 깜빠뉴", "13개", "12개", "한도 초과")]),
            ("날짜 · 매장 · 상품이 다름", ((main, walnut, "12-02 10:00", 1), (branch, walnut, "12-02 11:00", 2),
                                          (main, milk, "12-02 12:00", 3), (main, walnut, "12-03 10:00", 4)),
             [("12-02(수)", MAIN_STORE, "호두 깜빠뉴", "1개", "12개", "정상"),
              ("12-02(수)", "강남점 (09:00~21:00, 일요일 휴무)", "호두 깜빠뉴", "2개", "20개", "정상"),
              ("12-02(수)", MAIN_STORE, "우유 식빵", "3개", "20개", "정상"),
              ("12-03(목)", MAIN_STORE, "호두 깜빠뉴", "4개", "12개", "정상")]),
        ):
            with self.subTest(case=case), fresh_rows():
                for store, product, when, quantity in saved:  # 한도를 넘긴 상태는 화면으로 만들 수 없어 저장해 둔다
                    Reservation.objects.create(store=store, product=product, quantity=quantity,
                                               pickup_at=at(f"2026-{when}"), created_at=at("2026-12-01 10:00"))
                rows = status_rows(self.client)  # When
                self.assertEqual(rows, expected)  # Then
