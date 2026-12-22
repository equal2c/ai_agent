"""ID 검사(catalog/tests/ids.py)의 자체 테스트: 맞는 입력은 통과하고, 어긋난 입력은 잡는다.

가짜 매핑 · 테스트 파일을 문자열로만 만든다(디스크에 쓰지 않는다).
"""

from django.test import SimpleTestCase

from catalog.tests import ids

DOMAINS = ("CATALOG", "PRICING", "COMMON")
PATH = "catalog/tests/test_1_features.py"

FEATURE = "# 기능: 판매 중인 상품만 보인다 (R1) · F-CATALOG-001 · T-CATALOG-001-FUNC-001"
CASE = "# 경우: 판매 중 1개 → 1줄"
ENTRY = "`T-CATALOG-001-FUNC-001` → `test_r1_active` (판매 중 1개 → 1줄)"
ROW = f"| F-CATALOG-001 | 판매 중인 상품만 보인다 | `a.py` | {ENTRY} | R1 |"


def source(*comments, function="test_r1_active"):
    lines = ["class SampleTest:", *[f"    {c}" for c in comments], f"    def {function}(self):", "        pass"]
    return "\n".join(lines) + "\n"


def project(mapping=ROW, test=None, path=PATH):
    return {ids.MAP_PATH: mapping, path: source(FEATURE, CASE) if test is None else test}


def errors(files, domains=DOMAINS):
    return ids.format_errors(files, domains) + ids.duplicate_errors(files, domains) + ids.link_errors(files, domains)


class IdCheckSelfTest(SimpleTestCase):
    def assert_caught(self, files, message):
        found = errors(files)
        self.assertTrue(any(message in error for error in found), f"「{message}」를 못 잡았다: {found}")

    def test_matching_project_passes(self):
        self.assertEqual(errors(project()), [])

    def test_feature_without_number_passes(self):
        row = "| F-COMMON-001 | 화면이 열린다 | `a.py` | `T-COMMON-001-FUNC-001` → `test_pages_open` (홈 → 200) | — |"
        comments = ("# 기능: 화면이 열린다 (번호 없음) · F-COMMON-001 · T-COMMON-001-FUNC-001", "# 경우: 홈 → 200")
        files = project(row, source(*comments, function="test_pages_open"), "catalog/tests/test_smoke.py")
        self.assertEqual(errors(files), [])

    def test_number_without_digits_passes(self):
        row = ROW.replace("| R1 |", "| OK |").replace("test_r1_active", "test_ok_saved")
        files = project(row, source(FEATURE.replace("(R1)", "(OK)"), CASE, function="test_ok_saved"))
        self.assertEqual(errors(files), [])

    def test_row_with_empty_test_cell_passes(self):
        row = "| F-PRICING-001 | 정가가 보인다 | `a.py` |  | P1 |"
        self.assertEqual(errors(project(f"{ROW}\n{row}")), [])

    def test_helper_test_file_without_annotation_passes(self):
        files = {**project(), "catalog/tests/test_2_ids.py": source(function="test_id_format")}
        self.assertEqual(errors(files), [])

    def test_missing_case_line(self):
        self.assert_caught(project(test=source(FEATURE)), "「# 경우: 입력 → 정답」 줄이 없")

    def test_missing_feature_line(self):
        self.assert_caught(project(test=source(CASE)), "「# 기능:")

    def test_case_without_answer(self):
        self.assert_caught(project(test=source(FEATURE, "# 경우: 판매 중 1개")), "「# 경우: 입력 → 정답」 줄이 없")

    def test_function_not_in_mapping(self):
        self.assert_caught(project(mapping=""), "테스트가 매핑에 없다")

    def test_mapped_function_does_not_exist(self):
        self.assert_caught(project(ROW.replace("test_r1_active", "test_r1_gone")), "매핑의 테스트가 없다")

    def test_test_id_differs(self):
        comment = FEATURE.replace("FUNC-001", "FUNC-002")
        self.assert_caught(project(test=source(comment, CASE)), "테스트 ID이(가) 어긋난다")

    def test_feature_name_differs(self):
        comment = FEATURE.replace("상품만", "빵만")
        self.assert_caught(project(test=source(comment, CASE)), "기능 이름이(가) 어긋난다")

    def test_case_differs(self):
        self.assert_caught(project(test=source(FEATURE, "# 경우: 판매 중 2개 → 2줄")), "경우이(가) 어긋난다")

    def test_number_differs_from_function_name(self):
        files = project(ROW.replace("test_r1_active", "test_r2_active"), source(FEATURE, CASE, function="test_r2_active"))
        self.assert_caught(files, "함수 이름의 번호와 다르다")

    def test_entry_without_case(self):
        self.assert_caught(project(ROW.replace(" (판매 중 1개 → 1줄)", "")), "읽을 수 없다")

    def test_duplicate_ids(self):
        self.assert_caught(project(f"{ROW}\n{ROW}"), "번 있다")

    def test_bad_id_format(self):
        self.assert_caught(project(ROW.replace("F-CATALOG-001", "F-CATALOG-1")), "ID 형식이 틀렸다")

    def test_problem_3_file_is_reported_by_pickup_check(self):
        files = project("", source(function="test_c1_closed_day"), "reservations/tests/test_3_features.py")
        self.assertTrue(ids.link_errors(files, ("PICKUP",)))
        self.assertEqual(ids.link_errors(files, DOMAINS), [])
