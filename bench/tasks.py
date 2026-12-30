"""The benchmark's 48 tasks and their ground truth.

Every prompt is synthetic. Answers to the hard tasks are computed here by brute force
instead of being typed in by hand. The task list was fixed before the first model call.
Even positions inside each level form the development half, odd positions the held-out half.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from fractions import Fraction
from typing import Any

ANSWER = (
    "Solve the task. End your reply with one line that starts with ANSWER: "
    "followed by the final answer only, with no markup and no explanation."
)
JSON_ONLY = "Reply with one JSON value only. No code fence and no other text."
PYTHON = (
    "Reply with one ```python code block that contains the complete solution. "
    "Use the standard library only and do not print anything."
)
SQL = "Reply with one ```sql code block that contains a single SQLite query."


@dataclass(frozen=True)
class Task:
    id: str
    level: str  # what the author expected: easy, medium or hard. The router never sees it.
    split: str
    prompt: str
    system: str
    check: dict[str, Any]


def text(*accepted: str) -> dict[str, Any]:
    return {"type": "text", "accepted": list(accepted)}


def number(value: float) -> dict[str, Any]:
    return {"type": "number", "value": value}


# --- ground truth helpers -------------------------------------------------------------------


def lattice_paths(size: int, blocked: set[tuple[int, int]]) -> int:
    ways = {(0, 0): 1}
    for r in range(size):
        for c in range(size):
            if (r, c) != (0, 0):
                open_cell = (r, c) not in blocked
                ways[r, c] = (ways.get((r - 1, c), 0) + ways.get((r, c - 1), 0)) * open_cell
    return ways[size - 1, size - 1]


ITEMS = [(12, 24), (7, 13), (11, 23), (8, 15), (9, 16), (6, 11), (5, 9), (14, 28), (3, 5), (10, 19)]


def knapsack(capacity: int) -> int:
    return max(
        sum(v for _, v in chosen)
        for n in range(len(ITEMS) + 1)
        for chosen in itertools.combinations(ITEMS, n)
        if sum(w for w, _ in chosen) <= capacity
    )


DISTANCES = {
    "AB": 12, "AC": 29, "AD": 22, "AE": 13, "AF": 24, "BC": 19, "BD": 3, "BE": 25, "BF": 6,
    "CD": 21, "CE": 23, "CF": 28, "DE": 4, "DF": 5, "EF": 16,
}  # fmt: skip


def shortest_tour() -> int:
    def leg(a: str, b: str) -> int:
        return DISTANCES["".join(sorted(a + b))]

    return min(
        sum(leg(a, b) for a, b in itertools.pairwise(["A", *order, "A"]))
        for order in itertools.permutations("BCDEF")
    )


def register_machine() -> int:
    a, b, c = 7, 3, 1
    for step in range(1, 31):
        if a % 2 == 0:
            a, c = a // 2 + b, c + 1
        else:
            a, b = 3 * a - c, b + 1
        if a > 50:
            a -= 47
        if step % 5 == 0:
            b, c = c, b
    return a * 100 + b * 10 + c


MATRIX = [[3, -1, 2, 0, 4], [1, 5, -2, 3, 0], [2, 0, 4, -1, 1], [-3, 2, 1, 6, 2], [4, 1, 0, 2, -5]]


def determinant(m: list[list[int]]) -> int:
    if len(m) == 1:
        return m[0][0]
    return sum(
        (-1) ** j * m[0][j] * determinant([row[:j] + row[j + 1 :] for row in m[1:]])
        for j in range(len(m))
    )


PALINDROME_SOURCE = "gatewaycostcontrolroutermodelchoice"


def longest_palindromic_subsequence(s: str) -> int:
    n = len(s)
    best = [[0] * n for _ in range(n)]
    for i in reversed(range(n)):
        best[i][i] = 1
        for j in range(i + 1, n):
            if s[i] == s[j]:
                best[i][j] = (best[i + 1][j - 1] if j > i + 1 else 0) + 2
            else:
                best[i][j] = max(best[i + 1][j], best[i][j - 1])
    return best[0][n - 1]


LETTER_TEXT = (
    "The evening freight elevator between the seventeen warehouse levels seldom rested, "
    "because every engineer needed the same three reels of cable before the generator test. "
    "Even the forklift crew, who never complained, eventually asked whether someone "
    "had deliberately hidden the lever."
)

PUZZLE_CLUES = """1. Ada sits immediately to the left of the person who drinks tea.
2. The coffee drinker sits in seat 3.
3. Ben sits at one end.
4. Cleo sits somewhere to the right of Dan.
5. Dan does not drink water or milk.
6. Eli sits immediately next to the person who drinks milk.
7. The juice drinker sits in seat 1.
8. Ada drinks neither coffee nor juice.
9. Cleo does not drink milk."""


def puzzle_solutions() -> Iterator[tuple[tuple[str, ...], tuple[str, ...]]]:
    for people in itertools.permutations(["Ada", "Ben", "Cleo", "Dan", "Eli"]):
        for drinks in itertools.permutations(["tea", "coffee", "water", "milk", "juice"]):
            seat = {name: i for i, name in enumerate(people)}
            drink = {name: i for i, name in enumerate(drinks)}
            if (
                seat["Ada"] + 1 == drink["tea"]
                and drink["coffee"] == 2
                and seat["Ben"] in (0, 4)
                and seat["Cleo"] > seat["Dan"]
                and seat["Dan"] not in (drink["water"], drink["milk"])
                and abs(seat["Eli"] - drink["milk"]) == 1
                and drink["juice"] == 0
                and seat["Ada"] not in (drink["coffee"], drink["juice"])
                and seat["Cleo"] != drink["milk"]
            ):
                yield people, drinks


def binary_strings_without(length: int, pattern: str) -> int:
    strings = ("".join(bits) for bits in itertools.product("01", repeat=length))
    return sum(pattern not in s for s in strings)


def exactly_two_divisors(limit: int) -> int:
    return sum(sum(n % d == 0 for d in (3, 5, 7)) == 2 for n in range(1, limit + 1))


# --- tasks ------------------------------------------------------------------------------------

SHOP_SCHEMA = """CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT, country TEXT);
CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER, amount REAL, status TEXT);"""
SHOP_ROWS = """INSERT INTO customers VALUES (1,'Nord GmbH','DE'),(2,'Alpen AG','AT'),(3,'Seine SARL','FR'),(4,'Elbe KG','DE'),(5,'Leer Ltd','GB');
INSERT INTO orders VALUES (1,1,120,'paid'),(2,1,80,'open'),(3,2,300,'paid'),(4,4,50,'paid'),(5,4,70,'paid'),(6,3,40,'cancelled'),(7,1,30,'paid');"""
LOGIN_SCHEMA = (
    "CREATE TABLE logins (user_id INTEGER, day TEXT);  -- day is YYYY-MM-DD, rows may repeat"
)
LOGIN_ROWS = """INSERT INTO logins VALUES (1,'2026-02-26'),(1,'2026-02-27'),(1,'2026-02-28'),(1,'2026-03-01'),(1,'2026-03-01'),(1,'2026-03-05'),
(2,'2026-01-01'),(2,'2026-01-03'),(2,'2026-01-05'),(3,'2026-05-10'),(3,'2026-05-11'),(3,'2026-05-11'),(3,'2026-05-14'),(3,'2026-05-15'),(3,'2026-05-16');"""

EASY: list[tuple[str, str, dict[str, Any]]] = [
    ("Classify the sentiment of this review as positive, negative or neutral: "
     "'Delivery took three weeks and the box was crushed.'", ANSWER, text("negative")),
    ("Extract the email address from this text: 'Please write to Mia Sommer "
     "(mia.sommer@example.org) before Friday.'", ANSWER, text("mia.sommer@example.org")),
    ("Translate the English word 'Wednesday' into German.", ANSWER, text("Mittwoch")),
    ("What is the capital of Australia?", ANSWER, text("Canberra")),
    ("Turn this into a JSON object with the keys name, city and age (age as a number): "
     "'Jonas is 34 and lives in Bremen.'", JSON_ONLY,
     {"type": "json", "value": {"name": "Jonas", "city": "Bremen", "age": 34}}),
    ("Convert 2.5 kilometres to metres.", ANSWER, number(2500)),
    ("Which language is this sentence written in? 'Hvor ligger den nærmeste togstasjonen?' "
     "Answer in English.", ANSWER, text("Norwegian", "Norwegian (Bokmål)", "Norwegian Bokmål")),
    ("Extract the invoice total as a number: 'Subtotal EUR 210.00, shipping EUR 9.50, "
     "total EUR 219.50, due 14 May.'", ANSWER, number(219.5)),
    ("Write the date 3 March 2026 in ISO 8601 format.", ANSWER, text("2026-03-03")),
    ("Ordne die Anfrage genau einer Kategorie zu (Rechnung, Technik oder Versand): "
     "'Mein Paket ist seit Montag nicht angekommen.'", ANSWER, text("Versand")),
    ("Put these words in alphabetical order, separated by commas: pear, fig, apple, plum, date",
     ANSWER, text("apple, date, fig, pear, plum")),
    ("What is the plural of the English word 'criterion'?", ANSWER, text("criteria")),
    ("Is 97 a prime number? Answer yes or no.", ANSWER, text("yes")),
    ("How many items are in this list? red, green, blue, black, white, grey, pink",
     ANSWER, number(7)),
    ("Nenne nur die Telefonnummer aus dem Text: 'Rufen Sie Frau Beck unter 030 5550147 an, "
     "Zimmer 12.'", ANSWER, text("030 5550147", "0305550147")),
    ("Convert the text to uppercase: 'cheap models first'", ANSWER, text("CHEAP MODELS FIRST")),
]  # fmt: skip

MEDIUM: list[tuple[str, str, dict[str, Any]]] = [
    ("Write a Python function slugify(text) that lowercases the text, replaces ä, ö, ü and ß "
     "with ae, oe, ue and ss, turns every run of other characters that are not a-z or 0-9 into "
     "one hyphen, and strips hyphens from both ends.", PYTHON,
     {"type": "python", "tests": [
         "assert slugify('Größe & Übermaß') == 'groesse-uebermass'",
         "assert slugify('  --Hello,  World!  ') == 'hello-world'",
         "assert slugify('') == ''", "assert slugify('ÄÖÜ 42') == 'aeoeue-42'",
         "assert slugify('!!!') == ''"]}),
    (f"Given this SQLite schema:\n{SHOP_SCHEMA}\nWrite one SQL query that returns country and the "
     "sum of paid order amounts for each country with a paid total of at least 100, highest total "
     "first.", SQL,
     {"type": "sql", "setup": SHOP_SCHEMA + SHOP_ROWS, "rows": [["AT", 300], ["DE", 270]],
      "ordered": True}),
    ("Write a Python function find_postcodes(text) that uses a regular expression to return, in "
     "order, all German postcodes: exactly five digits that are not part of a longer number and "
     "not directly attached to a letter.", PYTHON,
     {"type": "python", "tests": [
         "assert find_postcodes('10115 Berlin, 20095 Hamburg') == ['10115', '20095']",
         "assert find_postcodes('Order 123456 and A12345') == []",
         "assert find_postcodes('D-80331, (50667)') == ['80331', '50667']",
         "assert find_postcodes('') == []"]}),
    ("A train leaves at 09:40 and travels 210 km at 90 km/h, stops for 12 minutes, then travels "
     "another 130 km at 120 km/h. At what time does it arrive? Give the answer as HH:MM.",
     ANSWER, text("13:17")),
    ("Berechne den Bruttobetrag der Rechnung in Euro: 3 Stühle zu je 49,90 EUR netto (19 % USt), "
     "12 Bücher zu je 8,00 EUR netto (7 % USt) und ein Rabatt von 10 % auf den gesamten "
     "Bruttobetrag. Runde erst am Ende auf zwei Nachkommastellen und schreibe die Zahl mit Punkt.",
     ANSWER, number(round((3 * 49.90 * 1.19 + 96 * 1.07) * 0.9, 2))),
    ("Extract the order as JSON with the keys customer (string), items (array of objects with sku, "
     "qty as a number and price as a number) and express (boolean). Prices must be per unit.\n"
     "'Hi, Tal here from Fjord Foods. We need 4 of SKU A-19 at 12 euros each and two dozen B-7, "
     "48 euros for the lot. No rush on this one.'", JSON_ONLY,
     {"type": "json", "value": {"customer": "Fjord Foods", "express": False, "items": [
         {"sku": "A-19", "qty": 4, "price": 12}, {"sku": "B-7", "qty": 24, "price": 2}]}}),
    ("A task starts on Thursday 30 April 2026 and takes 7 working days, counting the start day. "
     "Working days are Monday to Friday except 1 May 2026. On which date does it finish? Give the "
     "date as YYYY-MM-DD.", ANSWER, text("2026-05-11")),
    ("Write one English sentence of exactly 12 words that contains the word 'budget' and never "
     "uses the letter z or a comma.", ANSWER,
     {"type": "sentence", "words": 12, "contains": ["budget"], "forbidden": ["z", ","]}),
    ("Write a Python function parse_duration(text) that turns strings such as '1h30m', '45s' or "
     "'2h5s' into seconds. Units must appear in the order h, m, s and at most once each. Raise "
     "ValueError for anything else, including an empty string.", PYTHON,
     {"type": "python", "tests": [
         "assert parse_duration('1h30m') == 5400", "assert parse_duration('2h5s') == 7205",
         "assert parse_duration('0s') == 0",
         "for bad in ['', '30m1h', '1h1h', '5', 'h', '-5m', '1h 5m']:\n"
         "    try:\n        parse_duration(bad)\n"
         "    except ValueError:\n        continue\n"
         "    raise AssertionError(bad)"]}),
    (f"Given this SQLite schema:\n{SHOP_SCHEMA}\nWrite one SQL query that returns the names of all "
     "customers without any paid order, including customers without orders, in alphabetical order.",
     SQL, {"type": "sql", "setup": SHOP_SCHEMA + SHOP_ROWS,
           "rows": [["Leer Ltd"], ["Seine SARL"]], "ordered": True}),
    ("What does this Python code print?\n```python\ndef f(x, acc=[]):\n    acc.append(x)\n"
     "    return acc[-2:]\n\nf(1)\nf(2, [])\nf(3)\nprint(sum(f(4)) + len(f(5)))\n```",
     ANSWER, number(9)),
    ("Two fair six-sided dice are rolled. What is the probability that the product of the two "
     "numbers is divisible by 6? Give a reduced fraction.", ANSWER,
     text(str(Fraction(sum(a * b % 6 == 0 for a in range(1, 7) for b in range(1, 7)), 36)))),
    ("Room bookings: A 09:00-10:30, B 10:30-11:00, C 10:15-11:15, D 11:15-12:00, E 11:45-12:30, "
     "F 08:30-09:00. Two bookings conflict only if they share more than an instant. List every "
     "conflicting pair such as X-Y, letters in alphabetical order, pairs separated by commas.",
     ANSWER, text("A-C, B-C, D-E")),
    ("A machine uses 3.2 kW and runs 14 hours a day for 25 days. Electricity costs 28 cents per "
     "kWh, plus a fixed fee of 11.40 euros per month. The machine is idle for 20 percent of the "
     "running time and then uses a quarter of its power. What does the month cost in euros? Round "
     "to two decimals.", ANSWER, number(round(3.2 * 350 * (0.8 + 0.2 * 0.25) * 0.28 + 11.4, 2))),
    ("Policy: refunds are possible within 30 days of delivery. Opened software is never refundable. "
     "Members get 15 extra days. Items over 200 euros need a manager's approval. Today is 20 June "
     "2026. Decide for each case refund, reject or approval: (1) member, opened headphones, 80 "
     "euros, delivered 10 May; (2) non-member, sealed software, 250 euros, delivered 1 June; (3) "
     "member, opened software, 40 euros, delivered 18 June. Give the three decisions separated by "
     "commas.", ANSWER, text("refund, approval, reject")),
    ("Fix the bug in this function so that it returns the index of the first element that is not "
     "smaller than target, or len(items) if there is none:\n```python\ndef lower_bound(items, "
     "target):\n    lo, hi = 0, len(items) - 1\n    while lo < hi:\n        mid = (lo + hi) // 2\n"
     "        if items[mid] <= target:\n            lo = mid + 1\n        else:\n            hi = mid\n"
     "    return lo\n```", PYTHON,
     {"type": "python", "tests": [
         "assert lower_bound([1, 2, 2, 4], 2) == 1", "assert lower_bound([], 5) == 0",
         "assert lower_bound([1, 2, 3], 9) == 3", "assert lower_bound([1, 2, 3], 3) == 2",
         "assert lower_bound([5], 1) == 0"]}),
]  # fmt: skip

BLOCKED = {(1, 2), (3, 3), (2, 5), (5, 1), (4, 4)}
ITEM_TEXT = "; ".join(f"item {i}: weight {w}, value {v}" for i, (w, v) in enumerate(ITEMS, 1))
ROAD_TEXT = ", ".join(f"{pair[0]}-{pair[1]} {km}" for pair, km in DISTANCES.items())

HARD: list[tuple[str, str, dict[str, Any]]] = [
    ("A robot stands in the top-left cell of a 7 x 7 grid and may only move right or down. Rows and "
     "columns are numbered from 0. These cells are blocked: "
     f"{', '.join(map(str, sorted(BLOCKED)))} as (row, column). How many different paths lead to the "
     "bottom-right cell?", ANSWER, number(lattice_paths(7, BLOCKED))),
    ("Give the exact product of 487319 and 964573.", ANSWER, number(487319 * 964573)),
    (f"A bag holds at most 41 kg. Each item can be packed once. {ITEM_TEXT}. What is the maximum "
     "total value?", ANSWER, number(knapsack(41))),
    ("Five people (Ada, Ben, Cleo, Dan, Eli) sit in seats 1 to 5 from left to right. Each drinks "
     f"one of tea, coffee, water, milk, juice. Solve the puzzle:\n{PUZZLE_CLUES}\nList the people "
     "from seat 1 to seat 5, separated by commas.", ANSWER,
     text(", ".join(next(puzzle_solutions())[0]))),
    (f"How many times does the letter e (upper or lower case) occur in this text?\n{LETTER_TEXT}",
     ANSWER, number(LETTER_TEXT.lower().count("e"))),
    ("Simulate this machine. Start with a = 7, b = 3, c = 1. Repeat for step = 1 to 30: if a is "
     "even, set a to a/2 + b (old b) and add 1 to c; otherwise set a to 3a - c (old c) and add 1 to "
     "b. Then, if a is greater than 50, subtract 47 from a. Then, if step is divisible by 5, swap b "
     "and c. After all steps, report 100a + 10b + c.", ANSWER, number(register_machine())),
    ("How many integers from 1 to 5000 are divisible by exactly two of the numbers 3, 5 and 7?",
     ANSWER, number(exactly_two_divisors(5000))),
    (f"Road distances in km: {ROAD_TEXT}. What is the length of the shortest round trip that starts "
     "at A, visits every other town exactly once and returns to A?", ANSWER,
     number(shortest_tour())),
    ("Write a Python function evaluate(expression) for integer expressions with +, -, *, ^, "
     "parentheses, spaces and unary minus. ^ is right associative and binds tighter than unary "
     "minus, so -2^2 is -4, and 2^-1 must raise ValueError because exponents may not be negative. "
     "Raise ValueError for malformed input. Do not use eval, exec or ast.", PYTHON,
     {"type": "python", "tests": [
         "assert evaluate('2 + 3 * 4') == 14", "assert evaluate('2^3^2') == 512",
         "assert evaluate('-2^2') == -4", "assert evaluate('(-2)^2') == 4",
         "assert evaluate('--3') == 3", "assert evaluate('10 - 4 - 3') == 3",
         "assert evaluate('2*-3') == -6",
         "for bad in ['', '2^-1', '(1', '1 2', '3 +', ')', '2 $ 3']:\n"
         "    try:\n        evaluate(bad)\n"
         "    except ValueError:\n        continue\n"
         "    raise AssertionError(bad)"]}),
    ("What is the remainder when 3^2026 is divided by 1009?", ANSWER, number(pow(3, 2026, 1009))),
    ("Write a sentence of exactly 14 words in which the first letters of the words spell "
     "'costcontroller' in order. Every word must have at least 3 letters and no word may occur "
     "twice. Use only letters and spaces.", ANSWER,
     {"type": "acrostic", "letters": "costcontroller", "min_length": 3}),
    (f"Compute the determinant of this matrix (rows separated by semicolons): "
     f"{'; '.join(' '.join(map(str, row)) for row in MATRIX)}", ANSWER, number(determinant(MATRIX))),
    (f"Given this SQLite table:\n{LOGIN_SCHEMA}\nWrite one SQL query that returns user_id and the "
     "length in days of that user's longest streak of consecutive login days, ordered by user_id.",
     SQL, {"type": "sql", "setup": LOGIN_SCHEMA + "\n" + LOGIN_ROWS,
           "rows": [[1, 4], [2, 1], [3, 3]], "ordered": True}),
    ("Write a Python function free_slots(busy, day_start, day_end, minutes) that returns the free "
     "gaps of at least the given length as a list of (start, end) tuples in order. All times are "
     "integers in minutes. busy is an unsorted list of (start, end) tuples that may overlap, touch, "
     "be empty (start equal to end, which must be ignored) or reach outside the day. Do not modify "
     "the input.", PYTHON,
     {"type": "python", "tests": [
         "assert free_slots([], 0, 60, 30) == [(0, 60)]",
         "b = [(50, 70), (10, 20), (15, 30)]\n"
         "assert free_slots(b, 0, 100, 10) == [(0, 10), (30, 50), (70, 100)]\n"
         "assert b == [(50, 70), (10, 20), (15, 30)]",
         "assert free_slots([(30, 30)], 0, 60, 60) == [(0, 60)]",
         "assert free_slots([(-20, 10), (90, 200)], 0, 100, 5) == [(10, 90)]",
         "assert free_slots([(0, 100)], 0, 100, 1) == []",
         "assert free_slots([(200, 300), (-50, -10)], 0, 100, 100) == [(0, 100)]"]}),
    (f"What is the length of the longest palindromic subsequence of '{PALINDROME_SOURCE}'?", ANSWER,
     number(longest_palindromic_subsequence(PALINDROME_SOURCE))),
    ("How many binary strings of length 14 do not contain the block 1011?", ANSWER,
     number(binary_strings_without(14, "1011"))),
]  # fmt: skip


def all_tasks() -> list[Task]:
    tasks = []
    for level, rows in (("easy", EASY), ("medium", MEDIUM), ("hard", HARD)):
        for i, (prompt, system, check) in enumerate(rows):
            split = "dev" if i % 2 == 0 else "test"
            tasks.append(Task(f"{level}-{i + 1:02d}", level, split, prompt, system, check))
    return tasks


def as_dict(task: Task) -> dict[str, Any]:
    return asdict(task)
