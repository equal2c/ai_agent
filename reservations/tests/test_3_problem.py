"""문제 3 재현 테스트: 휴무 요일 판단과 하루 한도 합계가 업무 규칙과 다르다. 고치기 전에는 실패하는 것이 정상이다.

지금 = 2026-12-01(화) 14:00, 본점 08:00~20:00 월요일 휴무, 호두 깜빠뉴 본점 하루 한도 12개.
subTest 한 행이 끝나면 그 행에서 저장한 예약을 되돌려, 행끼리 예약이 섞이지 않는다.
실패 문구는 「날짜 시각 수량: 규칙 / 화면」이다. 화면 문구는 확인 번호까지 그대로 보인다.
"""

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity
from reservations.tests.flow import frozen_now, make_pickup_store, reserve, saved_counts
from reservations.tests.test_3_features import DONE, MAIN_STORE, fresh_rows, msg_over, shown, status_rows

MSG_MONDAY = "선택한 날(월요일)은 본점 휴무일입니다."


class PickupProblemCase(TestCase):
    def setUp(self):
        clock = frozen_now("2026-12-01 14:00")
        clock.__enter__()
        self.addCleanup(clock.__exit__, None, None, None)
        walnut = make_product("호두 깜빠뉴", make_category("식빵·하드빵", "bread"), slug="walnut-campagne")
        self.store = make_pickup_store("본점", opens=8, closes=20, closed_weekday=0)
        DailyCapacity.objects.create(store=self.store, product=walnut, daily_limit=12)

    def assert_screen(self, result, expected, day, time, quantity):
        """화면 문구가 규칙과 다르면 어떤 입력에서 무엇이 달랐는지 한 줄로 알린다."""
        rule = "예약 완료" if expected == DONE else expected
        message = f"{day} {time} {quantity}개: 규칙 「{rule}」 / 화면 「{result['message']}」"
        self.assertTrue(shown(result) == expected, message)


class PickupClosedDayTest(PickupProblemCase):
    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-004
    # 경우: 월요일 휴무인 본점, 12-07(월) 07:59 / 11:00 / 21:00 2개 → 셋 다 「선택한 날(월요일)은 본점 휴무일입니다.」(영업시간 안내보다 먼저), 저장 0건
    def test_c1_closed_day_comes_before_opening_hours(self):
        for time in (  # Given
            "07:59",
            "11:00",
            "21:00",
        ):
            with self.subTest(time=time), fresh_rows():
                result = reserve(self.client, self.store, "walnut-campagne", 2, "2026-12-07", time)  # When
                self.assert_screen(result, MSG_MONDAY, "2026-12-07", time, 2)  # Then
                self.assertEqual(saved_counts(), {"reservations": 0, "notifications": 0})

    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-003
    # 경우: 수요일 휴무인 강남점, 12-02(수) / 12-03(목) 11:00 → 「선택한 날(수요일)은 강남점 휴무일입니다.」 / 예약 완료
    def test_c1_each_store_uses_its_own_closed_day(self):
        branch = make_pickup_store("강남점", opens=8, closes=20, closed_weekday=2)  # Given
        for day, expected, saved in (
            ("2026-12-02", "선택한 날(수요일)은 강남점 휴무일입니다.", 0),
            ("2026-12-03", DONE, 1),
        ):
            with self.subTest(day=day), fresh_rows():
                result = reserve(self.client, branch, "walnut-campagne", 2, day, "11:00")  # When
                self.assert_screen(result, expected, day, "11:00", 2)  # Then
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-002
    # 경우: 월요일 휴무인 본점, 12-06(일) 11:00 2개 → 예약 완료, 예약 1건 · 알림 1건
    def test_c1_open_sunday_is_accepted(self):
        day = "2026-12-06"  # Given
        result = reserve(self.client, self.store, "walnut-campagne", 2, day, "11:00")  # When
        self.assert_screen(result, DONE, day, "11:00", 2)  # Then
        self.assertEqual(saved_counts(), {"reservations": 1, "notifications": 1})


class PickupDailyLimitTest(PickupProblemCase):
    # 기능: 하루 한도는 시각이 달라도 그날 합계로 센다 (C2) · F-PICKUP-009 · T-PICKUP-009-REG-001
    # 경우: 한도 12개, 12-02 11:00에 10개가 있을 때 12:00에 3개 / 10개 / 2개, 12-02 08:00에 10개와 12-03 08:00에 4개가 있을 때 12-02 19:30에 3개 / 2개(서울 날짜) → 3개 · 10개는 「남은 수량 2개」 거절, 2개는 예약 완료, 예약 현황 12-02 「정상」(한도 12개에 거절이면 합계 10개, 받으면 12개)
    def test_c2_daily_limit_counts_other_times_of_the_day(self):
        same_day = (("2026-12-02", "11:00", 10),)
        two_days = (("2026-12-02", "08:00", 10), ("2026-12-03", "08:00", 4))  # 서울 08:00은 UTC로 전날이다
        for prior, time, quantity, expected, saved, total in (  # Given
            (same_day, "12:00", 3, msg_over(2), 1, "10개"),
            (same_day, "12:00", 10, msg_over(2), 1, "10개"),
            (same_day, "12:00", 2, DONE, 2, "12개"),
            (two_days, "19:30", 3, msg_over(2), 2, "10개"),
            (two_days, "19:30", 2, DONE, 3, "12개"),
        ):
            with self.subTest(prior=prior, time=time, quantity=quantity), fresh_rows():
                for day, before_time, before in prior:
                    reserve(self.client, self.store, "walnut-campagne", before, day, before_time)
                result = reserve(self.client, self.store, "walnut-campagne", quantity, "2026-12-02", time)  # When
                self.assert_screen(result, expected, "2026-12-02", time, quantity)  # Then
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})
                self.assertEqual(status_rows(self.client)[0],
                                 ("12-02(수)", MAIN_STORE, "호두 깜빠뉴", total, "12개", "정상"))
