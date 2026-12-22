"""문제 3 회귀 테스트: 픽업 예약에서 지킬 기능(harness/CONTRACT-3.md 「지킬 기능」).

맞다고 볼 결과는 업무 규칙(docs/rules-3.md)으로 정했다.
지금 = 2026-12-01(화) 14:00, 본점 08:00~20:00 월요일 휴무, 호두 깜빠뉴 본점 하루 한도 12개.
픽업 날짜는 화~토로 잡는다(월 · 일의 휴무 판단은 재현 테스트가 맡는다). 다른 요일을 쓰는 곳은 그 안내보다 앞선 규칙에 걸리는 경우뿐이다.
"""

import re

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity, Reservation
from reservations.tests.flow import at, frozen_now, make_pickup_store, reserve, saved_counts

MSG_HOURS = "픽업 시각은 08:00~19:30 사이여야 합니다."
MSG_LEAD = "픽업은 지금부터 2시간 뒤부터 예약할 수 있습니다."
MSG_DAYS = "픽업은 오늘부터 7일 이내로만 예약할 수 있습니다."
MSG_QUANTITY = "한 번에 1~10개까지 예약할 수 있습니다."


def msg_over(left):
    return f"선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 {left}개)."


class PickupFeatureTest(TestCase):
    def setUp(self):
        clock = frozen_now("2026-12-01 14:00")
        clock.__enter__()
        self.addCleanup(clock.__exit__, None, None, None)
        self.category = make_category("식빵·하드빵", "bread")
        self.walnut = make_product("호두 깜빠뉴", self.category, slug="walnut-campagne")
        self.store = make_pickup_store("본점", opens=8, closes=20, closed_weekday=0)
        DailyCapacity.objects.create(store=self.store, product=self.walnut, daily_limit=12)

    def book(self, day, time, quantity=1, store=None, slug="walnut-campagne"):
        return reserve(self.client, store or self.store, slug, quantity, day, time)

    def assert_accepted(self, result):
        """예약 완료 화면: 방금 저장한 예약의 확인 번호가 보인다."""
        last = Reservation.objects.order_by("id").last()
        self.assertIsNotNone(last, result["message"])
        self.assertEqual(result["message"], f"예약 완료: 확인 번호 P{last.id:05d}")

    def assert_rejected(self, result, message, saved):
        """거절 안내가 그대로 보이고, 예약 · 알림 수는 늘지 않는다."""
        self.assertEqual(result["message"], message)
        self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    def status_rows(self):
        """「예약 현황」 표의 행: (픽업 날짜, 상품, 예약 합계, 하루 한도, 상태)."""
        html = self.client.get("/reservations/new/").content.decode("utf-8")
        table = re.search(r'id="reservation-status">(.*?)</table>', html, flags=re.S).group(1)
        rows = []
        for row in re.findall(r"<tr>(.*?)</tr>", table, flags=re.S):
            cells = {
                key: re.sub(r"<[^>]+>", "", value).strip()
                for key, value in re.findall(r'data-col="(\w+)">(.*?)</td>', row, flags=re.S)
            }
            if cells:
                rows.append(tuple(cells[key] for key in ("date", "product", "total", "limit", "state")))
        return rows

    # 기능: 규칙을 모두 지킨 예약은 받고, 예약 1건과 매장 알림 1건을 저장한다 (OK) · F-PICKUP-001 · T-PICKUP-001-FUNC-001
    # 경우: 12-02(수) 11:00 2개 → 예약 완료와 확인 번호, 예약 1건 · 알림 1건, 예약 현황 12-02 합계 2개 / 한도 12개 정상
    def test_ok_valid_reservation_saves_reservation_and_notification(self):
        result = self.book("2026-12-02", "11:00", 2)

        self.assert_accepted(result)
        self.assertEqual(saved_counts(), {"reservations": 1, "notifications": 1})
        saved = Reservation.objects.get()
        self.assertEqual((saved.store, saved.product, saved.quantity, saved.pickup_at),
                         (self.store, self.walnut, 2, at("2026-12-02 11:00")))
        self.assertEqual(self.status_rows(), [("12-02(수)", "호두 깜빠뉴", "2개", "12개", "정상")])

    # 기능: 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다 (RP2) · F-PICKUP-002 · T-PICKUP-002-FUNC-001
    # 경우: 12-02(수) 19:30 / 19:31 → 예약 완료 / 「픽업 시각은 08:00~19:30 사이여야 합니다.」
    def test_rp2_last_pickup_is_thirty_minutes_before_closing(self):
        self.assert_accepted(self.book("2026-12-02", "19:30"))
        self.assert_rejected(self.book("2026-12-02", "19:31"), MSG_HOURS, saved=1)

    # 기능: 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다 (RP2) · F-PICKUP-002 · T-PICKUP-002-FUNC-002
    # 경우: 12-02(수) 08:00 / 07:59 → 예약 완료 / 「픽업 시각은 08:00~19:30 사이여야 합니다.」
    def test_rp2_first_pickup_is_opening_time(self):
        self.assert_accepted(self.book("2026-12-02", "08:00"))
        self.assert_rejected(self.book("2026-12-02", "07:59"), MSG_HOURS, saved=1)

    # 기능: 픽업은 지금부터 2시간 뒤부터 받는다 (RP3) · F-PICKUP-003 · T-PICKUP-003-FUNC-001
    # 경우: 지금 14:00에 오늘 16:00 / 15:59 → 예약 완료 / 「픽업은 지금부터 2시간 뒤부터 예약할 수 있습니다.」
    def test_rp3_two_hours_lead_time(self):
        self.assert_accepted(self.book("2026-12-01", "16:00"))
        self.assert_rejected(self.book("2026-12-01", "15:59"), MSG_LEAD, saved=1)

    # 기능: 픽업 날짜는 오늘부터 7일 이내만 받는다 (RP4) · F-PICKUP-004 · T-PICKUP-004-FUNC-001
    # 경우: 12-08(화, 7일째) / 12-09(수, 8일째) → 예약 완료 / 「픽업은 오늘부터 7일 이내로만 예약할 수 있습니다.」
    def test_rp4_seventh_day_is_last_pickup_date(self):
        self.assert_accepted(self.book("2026-12-08", "11:00"))
        self.assert_rejected(self.book("2026-12-09", "11:00"), MSG_DAYS, saved=1)

    # 기능: 픽업 날짜는 오늘부터 7일 이내만 받는다 (RP4) · F-PICKUP-004 · T-PICKUP-004-FUNC-002
    # 경우: 오늘 12-01(화) / 어제 11-30의 16:00 → 예약 완료 / 「픽업은 오늘부터 7일 이내로만 예약할 수 있습니다.」
    def test_rp4_today_is_accepted_and_yesterday_is_not(self):
        self.assert_accepted(self.book("2026-12-01", "16:00"))
        self.assert_rejected(self.book("2026-11-30", "16:00"), MSG_DAYS, saved=1)

    # 기능: 한 번에 1~10개만 받는다 (RP5) · F-PICKUP-005 · T-PICKUP-005-FUNC-001
    # 경우: 10개 / 11개 → 예약 완료 / 「한 번에 1~10개까지 예약할 수 있습니다.」
    def test_rp5_ten_is_the_most_per_reservation(self):
        self.assert_accepted(self.book("2026-12-02", "11:00", 10))
        self.assert_rejected(self.book("2026-12-03", "11:00", 11), MSG_QUANTITY, saved=1)

    # 기능: 한 번에 1~10개만 받는다 (RP5) · F-PICKUP-005 · T-PICKUP-005-FUNC-002
    # 경우: 1개 / 0개 → 예약 완료 / 「한 번에 1~10개까지 예약할 수 있습니다.」
    def test_rp5_one_is_the_least_per_reservation(self):
        self.assert_accepted(self.book("2026-12-02", "11:00", 1))
        self.assert_rejected(self.book("2026-12-03", "11:00", 0), MSG_QUANTITY, saved=1)

    # 기능: 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다 (RP6) · F-PICKUP-006 · T-PICKUP-006-FUNC-001
    # 경우: 한도 12개, 12-02 12:00에 10개가 있을 때 같은 시각 3개 / 2개 / 그 뒤 1개 → 「남은 수량 2개」 거절 / 예약 완료 / 「남은 수량 0개」 거절
    def test_rp6_same_time_over_daily_limit_shows_remaining(self):
        self.assert_accepted(self.book("2026-12-02", "12:00", 10))
        self.assert_rejected(self.book("2026-12-02", "12:00", 3), msg_over(2), saved=1)
        self.assert_accepted(self.book("2026-12-02", "12:00", 2))
        self.assert_rejected(self.book("2026-12-02", "12:00", 1), msg_over(0), saved=2)

    # 기능: 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다 (RP6) · F-PICKUP-006 · T-PICKUP-006-FUNC-002
    # 경우: 다른 날 · 다른 매장 · 다른 상품에 10개씩 있을 때 12-02 본점 호두 깜빠뉴 10개, 이어서 2개 → 둘 다 예약 완료
    def test_rp6_other_day_store_and_product_are_not_counted(self):
        branch = make_pickup_store("강남점", opens=8, closes=20, closed_weekday=6)
        make_product("우유 식빵", self.category, slug="milk-bread")
        self.assert_accepted(self.book("2026-12-03", "12:00", 10))
        self.assert_accepted(self.book("2026-12-02", "12:00", 10, store=branch))
        self.assert_accepted(self.book("2026-12-02", "12:00", 10, slug="milk-bread"))

        self.assert_accepted(self.book("2026-12-02", "12:00", 10))
        self.assert_accepted(self.book("2026-12-02", "12:00", 2))
        self.assertEqual(saved_counts(), {"reservations": 5, "notifications": 5})

    # 기능: 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다 (RP6) · F-PICKUP-006 · T-PICKUP-006-FUNC-003
    # 경우: 한도를 정하지 않은 상품(20개)에 10개 + 10개, 이어서 1개 → 예약 완료 2건 뒤 「남은 수량 0개」 거절
    def test_rp6_default_daily_limit_is_twenty(self):
        make_product("우유 식빵", self.category, slug="milk-bread")
        self.assert_accepted(self.book("2026-12-02", "12:00", 10, slug="milk-bread"))
        self.assert_accepted(self.book("2026-12-02", "12:00", 10, slug="milk-bread"))
        self.assert_rejected(self.book("2026-12-02", "12:00", 1, slug="milk-bread"), msg_over(0), saved=2)

    # 기능: 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다 (PRIO) · F-PICKUP-007 · T-PICKUP-007-FUNC-001
    # 경우: 11개 + 8일 뒤 21:00 / 11개 + 월요일 21:00 → 둘 다 「한 번에 1~10개까지 예약할 수 있습니다.」
    def test_prio_quantity_comes_first(self):
        self.assert_rejected(self.book("2026-12-09", "21:00", 11), MSG_QUANTITY, saved=0)
        self.assert_rejected(self.book("2026-12-07", "21:00", 11), MSG_QUANTITY, saved=0)

    # 기능: 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다 (PRIO) · F-PICKUP-007 · T-PICKUP-007-FUNC-002
    # 경우: 8일 뒤 21:00 / 8일 넘은 월요일(12-14) 21:00 → 둘 다 「픽업은 오늘부터 7일 이내로만 예약할 수 있습니다.」
    def test_prio_date_range_comes_before_closed_day_and_hours(self):
        self.assert_rejected(self.book("2026-12-09", "21:00"), MSG_DAYS, saved=0)
        self.assert_rejected(self.book("2026-12-14", "21:00"), MSG_DAYS, saved=0)

    # 기능: 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다 (PRIO) · F-PICKUP-007 · T-PICKUP-007-FUNC-003
    # 경우: 오늘 07:00(영업 전 · 2시간 안) / 한도가 찬 오늘 15:00(2시간 안 · 한도 초과) → 영업시간 안내 / 2시간 안내
    def test_prio_hours_then_lead_time_then_limit(self):
        self.assert_rejected(self.book("2026-12-01", "07:00"), MSG_HOURS, saved=0)

        full = Reservation.objects.create(store=self.store, product=self.walnut, quantity=12,
                                          pickup_at=at("2026-12-01 15:00"), created_at=at("2026-12-01 10:00"))
        self.assertEqual(self.book("2026-12-01", "15:00")["message"], MSG_LEAD)
        self.assertEqual(list(Reservation.objects.all()), [full])
        self.assertEqual(saved_counts()["notifications"], 0)
