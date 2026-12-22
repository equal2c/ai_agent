# 문제 3 원인 분석 — 받으면 안 되는 픽업 예약

## 본 것
- 본점(월요일 휴무)인데 월요일 예약이 받아진다.
- 일요일 예약이 「월요일 휴무」로 거절된다.
- 하루 한도 12개인 호두 깜빠뉴가 시각을 바꾸면 20개까지 받아진다.

## 요청을 따라간 길
| 단계 | 파일:줄 | 하는 일 |
|---|---|---|
| URL | `bakery/urls.py:5`, `reservations/urls.py:8` | `/reservations/new/` → `reservation_new` |
| 뷰: 입력 해석 | `reservations/views.py:30-44` | 매장(+픽업 설정) · 상품 · 수량 · 날짜 · 시각, 서울 시각 `pickup_at` |
| 뷰: 규칙 판단 | `reservations/views.py:47-70` | 수량 → 날짜 범위 → 휴무 → 영업시간 → 2시간 → 한도 |
| 뷰: 거절 | `reservations/views.py:72-75` | 안내 문구 + 예약 현황, 저장 없음 |
| 뷰: 저장 | `reservations/views.py:78-84` | 예약 1건 · 알림 1건, 완료 화면 |
| 현황 표 | `reservations/status.py:15-40`, `templates/reservations/_status.html` | 서울 날짜 · 매장 · 상품별 합계(표시용, 판단에 안 씀) |
| 모델 | `reservations/models.py:11-37` | `closed_weekday` 0=월 … 6=일, `pickup_at` 일시 |
| 공용 | `templates/base.html`, `catalog/context_processors.py:6-13` | 머리글 · 등급 · 장바구니 수(예약 판단과 무관) |

## 원인 ① 휴무 요일 번호가 어긋남
`views.py:51`: `int(pickup_date.strftime("%w")) == setting.closed_weekday`

`%w`는 0=일 … 6=토이고, 설정은 0=월 … 6=일이다. 안내 문구의 요일은 `WEEKDAYS[setting.closed_weekday]`라서 거절한 날이 언제든 설정의 요일 이름이 나온다.

| 입력 | %w | 본점 휴무(0)와 같나 | 화면 | 규칙 |
|---|---|---|---|---|
| 12-07(월) 11:00 2개 | 1 | 아니오 | 예약 완료 | 휴무 거절 |
| 12-06(일) 11:00 2개 | 0 | 예 | 「월요일 휴무」 거절 | 예약 완료 |

모든 매장이 하루씩 밀린다(seed `reservations/seeding.py:11-20` 기준, 코드 계산): 강남점(일 휴무)은 토요일을, 판교점(화)은 월요일을, 일산점(수)은 화요일을 거절한다.

## 원인 ② 하루 합계가 아니라 같은 시각의 합계
`views.py:66`: `Reservation.objects.filter(store=store, product=product, pickup_at=pickup_at)`

`pickup_at`은 날짜 + 시각이라 시각이 다른 예약은 세지 않는다.

| 먼저 있던 예약 | 이번 예약 | 코드의 already | 화면 | 규칙(그날 합계) |
|---|---|---|---|---|
| 없음 | 12-02 11:00 10개 | 0 | 접수 | 접수 |
| 11:00 10개 | 12:00 10개 | 0 | 접수(총 20) | 거절, 남은 2개 |
| 11:00 10개 | 12:00 3개 | 0 | 접수 | 거절, 남은 2개 |
| 11:00 10개 | 12:00 2개 | 0 | 접수 | 접수 |

예약 현황 표(`status.py:25-26`)는 날짜로 더하므로 같은 데이터를 「20개 / 12개, 한도 초과」로 보여 준다(코드 계산).

## 한 원인인가
서로 다른 원인이다. ①은 요일 비교식(51줄), ②는 합계 조회 조건(66줄)이며 쓰는 값이 겹치지 않는다. 하나만 고치면 다른 증상은 남는다(코드 읽기로 판단, 실행하지 않음). 공통점은 같은 함수에 있다는 것뿐이다.

## 고칠 방법
| 대상 | 방법 | 바꾸는 파일 | 기대 결과 | 단점 · 판단 |
|---|---|---|---|---|
| ① A (추천) | `pickup_date.weekday()` | `reservations/views.py` | 12-07 거절, 12-06 접수 | 없음. 설정과 같은 번호 |
| ① B | 설정 번호를 `%w`에 맞춤 | 모델 도움말 · `label` · seed · 현황 표 · 테스트 도구 · 데이터 | 같음 | 파일이 많고 고치면 안 되는 seed · 도구를 건드려 버림 |
| ② A (추천) | `pickup_at__date=pickup_date` | `reservations/views.py` | 10+3 거절(남은 2), 10+2 접수 | `TIME_ZONE`(Asia/Seoul) 기준 날짜에 의존 |
| ② B | 서울 0시 ~ 다음 날 0시 범위 조회 | `reservations/views.py` | 같음 | 코드가 더 길다 |

`status.daily_status()`를 판단에 재사용하는 방법은 표시용 함수가 전체 예약을 읽고 문자열 라벨로 묶어서 택하지 않았다.

### 틀리기 쉬운 점
- UTC 날짜로 자르지 않는다. 서울 08:00은 UTC로 전날 23:00이다.
- `isoweekday()`(1=월)나 `__week_day`(1=일)는 번호가 다르다.
- `WEEKDAYS`, 설정값, 안내 문구, 판단 순서는 바꾸지 않는다.
- 매장 · 상품 조건은 그대로 둔다. 다른 매장 · 상품 · 날짜는 세지 않는다.
- 이미 한도를 넘어 저장된 예약은 남는다. 남은 수량은 `max(…, 0)`이라 0개로 안내된다.
- (추측, 범위 밖) 합계 확인과 저장 사이에 잠금이 없어 동시 요청은 한도를 넘길 수 있다. 확인하지 않았다.

## 범위
- 수정 파일: `reservations/views.py`
- 건드리지 않을 파일: `reservations/status.py` · `models.py` · `urls.py` · `seeding.py` · `migrations/`, `templates/reservations/`, `templates/base.html`, `templates/partials/`, `bakery/settings.py`, `catalog/`
- 함께 영향받는 화면: 픽업 예약의 처음 · 거절 · 완료 화면과 예약 현황 표. 다른 화면은 `reservation_new`를 쓰지 않는다(링크만: `templates/partials/nav_extra.html:2`, `templates/reservations/done.html:10`).

## 지킬 기능 후보
- 규칙을 지킨 예약의 접수 · 예약 1건 · 알림 1건 (OK)
- 영업시간과 마감 30분 전 (RP2), 2시간 뒤부터 (RP3), 7일 이내 (RP4), 1~10개 (RP5)
- 하루 한도 초과 거절과 남은 수량 안내 (RP6)
- 안내 우선순위 (PRIO)
- 예약 현황 표의 합계 · 하루 한도 · 상태 (새 기능)
- 테스트 주의: 회귀 테스트의 픽업일은 화~토로 잡는다. 지금 코드에서 월 · 일은 ①에 걸린다.
