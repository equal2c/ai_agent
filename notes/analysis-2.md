# 문제 2 원인 분석 — 골드 회원 금액이 화면마다 다르다

## 관측값
- 호두 깜빠뉴(정가 4,350원), 골드, 2개: 목록 · 상세 3,910원 / 장바구니 단가 3,920원 · 합계 7,840원 / 주문 7,820원 / 배너 「골드 회원 10% 할인」.
- 규칙(P2 · P3): 4,350 × 90 ÷ 100 = 3,915 → 3,910원, × 2 = 7,820원. 틀린 곳은 장바구니다.

## 코드 흐름
| 단계 | 파일:줄 | 하는 일 |
|---|---|---|
| 설정 | `bakery/settings.py:69` | `MEMBER_DISCOUNT_RATES = {"basic": 0, "gold": 10}` |
| 공용 | `catalog/context_processors.py:6-13` | 세션 `member_tier`를 모든 화면에 넘김(할인율은 안 넘김) |
| 헤더 | `templates/base.html:57` → `templates/partials/header_extra.html:11` | 골드면 「골드 회원 10% 할인」(문구 고정) |
| 목록 `/products/` | `catalog/urls.py:9` → `catalog/views.py:27` → `product_list.html:22` → `templatetags/member.py:14-18` | 설정 할인율, 정수 계산, 10원 미만 버림 |
| 상세 `/products/<slug>/` | `catalog/urls.py:10` → `shop_views.py:14-19` → `product_detail.html:9` | 설정 할인율, 정수 계산, 10원 미만 버림(필터와 같은 식을 따로 적음) |
| 장바구니 `/cart/` | `catalog/urls.py:12` → `shop_views.py:59-75` → `cart.html:13,15,20` | `× 0.9` 후 10원 단위 **반올림** |
| 주문 `/order/` | `catalog/urls.py:15` → `shop_views.py:79-101` | `× 0.9` 후 10원 미만 버림, `Order` · `OrderLine`에 저장 |
| 주문 완료 `/order/<번호>/` | `shop_views.py:104-106` → `order_complete.html:12,14,19` | 저장된 값을 그대로 표시(재계산 없음) |

## 원인
회원가 계산이 네 곳(필터, 상세, 장바구니, 주문)에 따로 적혀 있고, 배너는 문구가 고정돼 있다.
- 상세: 4,350 × (100 − 10) // 100 = 3,915 → 3,915 − 3,915 % 10 = **3,910**
- 장바구니: `int(Decimal(4350 * 0.9).quantize(Decimal("1E1"), ROUND_HALF_UP))` → 3915.0의 일의 자리 5를 올려 **3,920** (2개 7,840)
- 주문: int(4350 * 0.9) // 10 * 10 = **3,910** (2개 7,820)

두 관측 금액과 나머지 관측값이 모두 이 계산으로 나온다. 정가 × 0.9의 일의 자리가 5 이상인 상품은 장바구니 단가가 10원 더 비싸게 보인다.

## 15%로 바꿀 때 지금 코드에서 고칠 곳: 4곳
1. `bakery/settings.py:69` — 설정값(운영팀이 바꾼다)
2. `catalog/shop_views.py:70` — 장바구니 `0.9`
3. `catalog/shop_views.py:92` — 주문 `0.9`
4. `templates/partials/header_extra.html:11` — 배너 `10%`

(주석 `shop_views.py:69`, `:92`의 「10%」는 동작과 무관해 세지 않음.)
측정(`measure.py 2 --label analysis`): 설정 반영 화면 2/5(목록 · 상세만), 설정 참조 2곳(`shop_views.py:17`, `member.py:16`), 하드코딩 3곳, 15%로 바꿀 곳 4곳.

## 고칠 방법 견주기
| | 방법 A (추천) | 방법 B |
|---|---|---|
| 바꾸는 것 | `member.py`에 할인율 조회(설정을 읽는 유일한 줄)와 회원가 계산. `shop_views.py` 세 화면이 호출. 배너는 `{% load member %}` + 할인율 필터 | 새 `catalog/pricing.py`에 계산. 필터 · 뷰가 호출하고 context processor가 배너에 할인율 전달 |
| 파일 | 3: `catalog/templatetags/member.py`, `catalog/shop_views.py`, `templates/partials/header_extra.html` | 5: 위 3개 + `catalog/pricing.py`, `catalog/context_processors.py` |
| 결과 | 골드 10%: 다섯 곳 3,910원, 합계 7,820원. 15%: 3,690원, 배너 「골드 회원 15% 할인」. 설정 참조 1곳, 하드코딩 0곳 | 같음 |
| 단점 | 뷰가 템플릿 태그 모듈을 import한다 | 파일이 더 많고 모든 화면이 실행하는 context processor를 바꾼다 |

장바구니 반올림만 버림으로 바꾸는 방법(파일 1개)은 15%일 때 장바구니 · 주문 · 배너가 따라가지 않고 제약 1 · 2를 어겨 버렸다.

### 틀리기 쉬운 점
- 일반 등급은 정가 그대로여야 한다. 장바구니 · 주문에서 버림 계산을 일반 등급에도 그대로 태우면 10원 미만이 있는 정가가 잘린다(P1). 등급 분기를 두거나 할인율 0이면 정가를 돌려준다.
- 계산은 정수로만 한다(`0.9` 같은 실수 곱 금지).
- `include`된 템플릿은 태그를 물려받지 않으므로 `header_extra.html`에 `{% load member %}`가 필요하다. 이 파일이 깨지면 모든 화면이 깨진다.
- 템플릿에 `10%`를 주석으로도 남기지 않는다. 설정 접근(`settings.MEMBER_DISCOUNT_RATES`)은 코드 한 줄만 둔다(G2).
- 배너 문구와 금액 표시 형식은 그대로 둔다(제약 4).

## 범위
- 수정 파일: `catalog/templatetags/member.py` · `catalog/shop_views.py` · `templates/partials/header_extra.html`
- 건드리지 않을 파일: `bakery/settings.py`, `catalog/context_processors.py`, `catalog/views.py`, `catalog/models.py`, `catalog/urls.py`, `catalog/templatetags/bakery_format.py`, `templates/base.html`, `templates/catalog/`의 화면 템플릿, `reservations/`, 테스트, `harness/`의 `.py`, seed, `bakery/diagnostics.py`
- 함께 영향받는 화면: 헤더를 쓰는 모든 화면(홈 · 목록 · 상세 · 장바구니 · 주문 완료 · 픽업 예약 · 예약 완료), `member.py`를 불러 쓰는 상품 목록
- 영향 요약: 파일 3개를 바꾸면 목록 · 상세의 회원가, 장바구니의 단가 · 줄 금액 · 합계, 주문에 저장되는 금액, 모든 화면 헤더의 배너와 등급 선택이 영향을 받는다.

## 지킬 기능 후보
- P1 일반 등급 정가, P2 골드 회원가(버릴 끝자리가 있는 정가와 없는 정가, 버림과 반올림이 갈리는 5 포함), P3 줄 금액 · 합계, P4 배너 할인율
- 새 기능: 상세 화면의 열림 · 재료 · 재고 · 별점, 주문 저장과 장바구니 비움, 모든 화면의 등급 선택과 열림, 일반 등급에는 배너 없음
- 과거 주문 금액은 저장값 그대로(설정이 바뀌어도 다시 계산하지 않음)
