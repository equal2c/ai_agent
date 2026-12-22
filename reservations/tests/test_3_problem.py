"""문제 3 재현 테스트: 휴무 요일 판단과 하루 한도 합계가 업무 규칙과 다르다. 고치기 전에는 실패하는 것이 정상이다.

지금 = 2026-12-01(화) 14:00, 본점 08:00~20:00 월요일 휴무, 호두 깜빠뉴 본점 하루 한도 12개.
"""

import re

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity
from reservations.tests.flow import frozen_now, make_pickup_store, reserve, saved_counts

MSG_MONDAY = "선택한 날(월요일)은 본점 휴무일입니다."
MSG_OVER = "선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 2개)."
DONE = "예약 완료: 확인 번호 "


class PickupProblemCase(TestCase):
    def setUp(self):
        clock = frozen_now("2026-12-01 14:00")
        clock.__enter__()
        self.addCleanup(clock.__exit__, None, None, None)
        walnut = make_product("호두 깜빠뉴", make_category("식빵·하드빵", "bread"), slug="walnut-campagne")
        self.store = make_pickup_store("본점", opens=8, closes=20, closed_weekday=0)
        DailyCapacity.objects.create(store=self.store, product=walnut, daily_limit=12)

    def book(self, day, time, quantity=2, store=None):
        return reserve(self.client, store or self.store, "walnut-campagne", quantity, day, time)

    def assert_accepted(self, result):
        self.assertTrue(result["message"].startswith(DONE), result["message"])

    def assert_saved(self, count):
        self.assertEqual(saved_counts(), {"reservations": count, "notifications": count})


class PickupClosedDayTest(PickupProblemCase):
    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-001
    # 경우: 월요일 휴무인 본점, 12-07(월) 11:00 2개 → 「선택한 날(월요일)은 본점 휴무일입니다.」, 저장 0건
    def test_c1_closed_monday_is_rejected(self):
        self.assertEqual(self.book("2026-12-07", "11:00")["message"], MSG_MONDAY)
        self.assert_saved(0)

    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-002
    # 경우: 월요일 휴무인 본점, 12-06(일) 11:00 2개 → 예약 완료, 예약 1건 · 알림 1건
    def test_c1_open_sunday_is_accepted(self):
        self.assert_accepted(self.book("2026-12-06", "11:00"))
        self.assert_saved(1)

    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-003
    # 경우: 수요일 휴무인 강남점, 12-02(수) / 12-03(목) 11:00 → 「선택한 날(수요일)은 강남점 휴무일입니다.」 / 예약 완료
    def test_c1_each_store_uses_its_own_closed_day(self):
        branch = make_pickup_store("강남점", opens=8, closes=20, closed_weekday=2)

        self.assertEqual(self.book("2026-12-02", "11:00", store=branch)["message"],
                         "선택한 날(수요일)은 강남점 휴무일입니다.")
        self.assert_saved(0)
        self.assert_accepted(self.book("2026-12-03", "11:00", store=branch))
        self.assert_saved(1)

    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-004
    # 경우: 휴무인 12-07(월)의 영업시간 밖 21:00 → 영업시간 안내가 아니라 「선택한 날(월요일)은 본점 휴무일입니다.」
    def test_c1_closed_day_comes_before_opening_hours(self):
        self.assertEqual(self.book("2026-12-07", "21:00")["message"], MSG_MONDAY)
        self.assert_saved(0)


class PickupDailyLimitTest(PickupProblemCase):
    def status_totals(self):
        """「예약 현황」 표의 (예약 합계, 하루 한도, 상태)."""
        html = self.client.get("/reservations/new/").content.decode("utf-8")
        return [
            tuple(re.sub(r"<[^>]+>", "", re.search(rf'data-col="{key}">(.*?)</td>', row, flags=re.S).group(1)).strip()
                  for key in ("total", "limit", "state"))
            for row in re.findall(r"<tr>(.*?)</tr>", html, flags=re.S)
            if 'data-col="total"' in row
        ]

    # 기능: 하루 한도는 시각이 달라도 그날 합계로 센다 (C2) · F-PICKUP-009 · T-PICKUP-009-REG-001
    # 경우: 한도 12개, 12-02 11:00에 10개가 있을 때 12:00에 10개 / 3개 / 2개 → 「남은 수량 2개」 거절 2번 / 예약 완료, 예약 현황 12개 정상
    def test_c2_daily_limit_counts_other_times_of_the_day(self):
        self.assert_accepted(self.book("2026-12-02", "11:00", 10))

        self.assertEqual(self.book("2026-12-02", "12:00", 10)["message"], MSG_OVER)
        self.assertEqual(self.book("2026-12-02", "12:00", 3)["message"], MSG_OVER)
        self.assert_saved(1)
        self.assert_accepted(self.book("2026-12-02", "12:00", 2))
        self.assert_saved(2)
        self.assertEqual(self.status_totals(), [("12개", "12개", "정상")])

    # 기능: 하루 한도는 시각이 달라도 그날 합계로 센다 (C2) · F-PICKUP-009 · T-PICKUP-009-REG-002
    # 경우: 12-02 08:00에 10개, 12-03 08:00에 4개가 있을 때 12-02 19:30에 3개 / 2개 → 「남은 수량 2개」 거절 / 예약 완료
    def test_c2_day_is_counted_in_seoul_time(self):
        self.assert_accepted(self.book("2026-12-02", "08:00", 10))
        self.assert_accepted(self.book("2026-12-03", "08:00", 4))

        self.assertEqual(self.book("2026-12-02", "19:30", 3)["message"], MSG_OVER)
        self.assert_saved(2)
        self.assert_accepted(self.book("2026-12-02", "19:30", 2))
        self.assert_saved(3)
