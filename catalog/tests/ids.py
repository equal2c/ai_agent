"""ID 검사 공통 로직: 매핑(notes/FEATURE_MAP.md) · 테스트 주석 · 체크리스트가 서로 맞는지 본다.

기준은 CLAUDE.md 「ID 규칙」 · 「매핑 규칙」이다. 검사 함수는 {경로: 내용}만 받으므로
자체 테스트(test_ids_self.py)는 파일을 만들지 않고 가짜 내용을 넣는다.
"""

import ast
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
MAP_PATH = "notes/FEATURE_MAP.md"
NO_NUMBER = "번호 없음"  # 검증 기준에 없는 기능의 주석 표기. 매핑의 번호 칸은 「—」

DOMAINS = ("CATALOG", "PRICING", "PICKUP", "COMMON")
TYPES = ("FUNC", "REG", "INT", "PERF")

TOKEN = re.compile(r"(?<![A-Za-z0-9_-])[FT]-[A-Z][A-Za-z0-9_-]*")
NUMBER = r"(?!000)\d{3}"
FEATURE_ID = re.compile(rf"F-({'|'.join(DOMAINS)})-{NUMBER}")
TEST_ID = re.compile(rf"T-({'|'.join(DOMAINS)})-{NUMBER}-({'|'.join(TYPES)})-{NUMBER}")

ENTRY = re.compile(r"`(?P<test_id>T-[\w-]+)` → `(?P<function>test\w*)` \((?P<case>.+ → .+)\)")
FEATURE_LINE = re.compile(
    rf"# 기능: (?P<name>.+) \((?P<number>[A-Z]+\d*|{NO_NUMBER})\) · (?P<feature>F-\S+) · (?P<test_id>T-\S+)"
)
CASE_LINE = re.compile(r"# 경우: (?P<case>.+ → .+)")

# 이 파일들의 테스트는 모두 주석 두 줄과 매핑 행이 있어야 한다
REQUIRED_FILE = re.compile(r"test_\d+_(features|problem)\.py|test_smoke\.py")


@dataclass
class Row:
    feature: str
    name: str
    tests: str
    number: str


@dataclass
class Function:
    path: str
    name: str
    comments: list  # 함수 바로 위 주석 줄(위에서 아래 순서)

    @property
    def annotation(self):
        """(「기능」 줄, 「경우」 줄)의 읽은 결과. 함수 바로 위 두 줄이 아니면 None."""
        feature = FEATURE_LINE.fullmatch(self.comments[-2]) if len(self.comments) > 1 else None
        case = CASE_LINE.fullmatch(self.comments[-1]) if self.comments else None
        return feature, case

    @property
    def number(self):
        # 숫자가 없는 검증 기준 번호는 OK · PRIO뿐이다. 그 밖(test_pages_open)은 번호가 없는 테스트다
        match = re.match(r"test_([a-z]+\d+|ok|prio)_", self.name)
        return match.group(1).upper() if match else NO_NUMBER

    @property
    def owner(self):
        """주석 · 매핑이 빠졌을 때 어느 검사가 보고하나: 문제 3 파일은 PICKUP, 나머지는 COMMON."""
        return "PICKUP" if PurePosixPath(self.path).name.startswith("test_3_") else "COMMON"


def load(root=ROOT):
    paths = [root / MAP_PATH, *sorted(root.glob("notes/keep-*.md")), *sorted(root.glob("*/tests/test*.py"))]
    return {path.relative_to(root).as_posix(): path.read_text(encoding="utf-8") for path in paths}


def _owned(token, domains):
    """이 도메인 묶음이 검사할 ID인가. 모르는 도메인(오타)은 COMMON을 맡은 쪽이 본다."""
    parts = token.split("-")
    domain = parts[1] if len(parts) > 1 else ""
    return domain in domains or (domain not in DOMAINS and "COMMON" in domains)


def mapping_rows(files):
    rows = []
    for line in files[MAP_PATH].splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells[0].strip("`★ ").startswith("F-"):
            cells += [""] * (5 - len(cells))
            rows.append(Row(cells[0].strip("`★ "), cells[1], cells[3], cells[4]))
    return rows


def mapping_tests(files):
    """매핑의 테스트 항목: (행, ENTRY 읽은 결과). 테스트 칸이 빈 행은 없다."""
    return [
        (row, match)
        for row in mapping_rows(files)
        for match in (ENTRY.fullmatch(entry.strip()) for entry in row.tests.split("<br>"))
        if match
    ]


def test_functions(files):
    """주석 두 줄과 매핑이 있어야 하는 테스트 함수: 문제 · 공통 파일의 전부와, 「기능」 줄을 단 함수."""
    found = []
    for path, source in files.items():
        if not path.endswith(".py"):
            continue
        lines = source.splitlines()
        required = REQUIRED_FILE.fullmatch(PurePosixPath(path).name)
        for node in ast.parse(source).body:
            if not isinstance(node, ast.ClassDef):
                continue
            for method in node.body:
                if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)) or not method.name.startswith("test"):
                    continue
                index = min([method.lineno] + [d.lineno for d in method.decorator_list]) - 2
                comments = []
                while index >= 0 and lines[index].strip().startswith("#"):
                    comments.insert(0, lines[index].strip())
                    index -= 1
                if required or any(comment.startswith("# 기능:") for comment in comments):
                    found.append(Function(path, method.name, comments))
    return found


def format_errors(files, domains):
    errors = []
    for path, text in files.items():
        for number, line in enumerate(text.splitlines(), 1):
            if path.endswith(".py") and not line.strip().startswith("#"):
                continue
            for token in TOKEN.findall(line):
                pattern = FEATURE_ID if token.startswith("F-") else TEST_ID
                if _owned(token, domains) and not pattern.fullmatch(token):
                    errors.append(f"{path}:{number} ID 형식이 틀렸다: {token}")

    for row in mapping_rows(files):
        if not _owned(row.feature, domains) or not row.tests:
            continue
        for entry in row.tests.split("<br>"):
            match = ENTRY.fullmatch(entry.strip())
            if not match:
                errors.append(f"{row.feature}: 테스트 칸을 「`ID` → `이름` (경우 → 정답)」으로 읽을 수 없다: {entry}")
            elif not match["test_id"].startswith(f"T-{row.feature[2:]}-"):
                errors.append(f"{row.feature}: 테스트 ID의 영역 · 번호가 행의 기능 ID와 다르다: {match['test_id']}")
    return errors


def duplicate_errors(files, domains):
    annotated = [feature["test_id"] for f in test_functions(files) if (feature := f.annotation[0])]
    groups = {
        "매핑의 기능 ID": [row.feature for row in mapping_rows(files)],
        "매핑의 테스트 ID": [match["test_id"] for _, match in mapping_tests(files)],
        "테스트 주석의 테스트 ID": annotated,
    }
    return [
        f"{name}가 {count}번 있다: {token}"
        for name, tokens in groups.items()
        for token, count in Counter(tokens).items()
        if count > 1 and _owned(token, domains)
    ]


def link_errors(files, domains):
    """매핑 ↔ 함수 이름 ↔ 주석 두 줄."""
    functions = test_functions(files)
    entries = mapping_tests(files)
    errors = []

    for function in functions:
        if function.owner not in domains:
            continue
        where = f"{function.path}:{function.name}"
        feature, case = function.annotation
        if not feature:
            errors.append(f"{where} 위에 「# 기능: 이름 (번호) · F-… · T-…」 줄이 없거나 형식이 틀렸다")
        if not case:
            errors.append(f"{where} 위에 「# 경우: 입력 → 정답」 줄이 없거나 형식이 틀렸다")
        if function.name not in {match["function"] for _, match in entries}:
            errors.append(f"{where} 테스트가 매핑에 없다")

    for row, match in entries:
        test_id = match["test_id"]
        if not _owned(test_id, domains):
            continue
        named = [f for f in functions if f.name == match["function"]]
        if len(named) != 1:
            problem = "매핑의 테스트가 없다" if not named else "같은 이름의 테스트가 여럿이다"
            errors.append(f"{test_id}: {problem}: {match['function']}")
            continue
        function = named[0]
        row_number = NO_NUMBER if row.number == "—" else row.number
        if row_number != function.number:
            errors.append(f"{test_id}: 매핑의 번호({row.number})가 함수 이름의 번호와 다르다: {function.name}")
        feature, case = function.annotation
        if not feature or not case:
            continue  # 위에서 이미 알렸다
        pairs = (
            ("테스트 ID", feature["test_id"], test_id),
            ("기능 ID", feature["feature"], row.feature),
            ("기능 이름", feature["name"], row.name),
            ("번호", feature["number"], function.number),
            ("경우", case["case"], match["case"]),
        )
        errors += [
            f"{test_id}: {label}이(가) 어긋난다 — 주석 「{actual}」, 매핑 · 함수 이름 「{expected}」"
            for label, actual, expected in pairs
            if actual != expected
        ]
    return errors
