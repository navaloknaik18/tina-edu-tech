"""Extensible language registry and curated multi-mode curriculum for TINA Coding Practice Agent.

New languages can be added simply by appending to LANGUAGES and adding items to PROBLEMS.
"""

from datetime import date
from typing import Any, Dict, List, Optional

MODES: List[Dict[str, str]] = [
    {"id": "learn", "name": "Learn Mode", "description": "Topic-wise explanations, examples, and checkpoint questions."},
    {"id": "practice", "name": "Practice Mode", "description": "Beginner to advanced problems evaluated against real test cases."},
    {"id": "debug", "name": "Debug Mode", "description": "Spot syntax & logic bugs, understand causes, and fix them."},
    {"id": "challenge", "name": "Challenge Mode", "description": "Daily challenge and progressive-difficulty coding trials."},
    {"id": "interview", "name": "Interview Mode", "description": "Coding interview problems with follow-up questions & complexity review."},
    {"id": "project", "name": "Project Mode", "description": "Practical mini-projects with step-by-step milestone tracking."},
]

VALID_MODE_IDS = {m["id"] for m in MODES}

LANGUAGES: Dict[str, Dict[str, Any]] = {
    "python": {
        "id": "python",
        "name": "Python",
        "ext": "py",
        "runner_type": "browser_pyodide",
        "runner_label": "Pyodide (in-browser sandbox)",
        "highlight_key": "python",
        "piston_lang": "python",
        "default_code": "# Write your Python code here\nname = input().strip() or 'Learner'\nprint(f'Hello, {name}!')\n",
    },
    "javascript": {
        "id": "javascript",
        "name": "JavaScript",
        "ext": "js",
        "runner_type": "browser_worker",
        "runner_label": "Web Worker (isolated sandbox)",
        "highlight_key": "javascript",
        "piston_lang": "javascript",
        "default_code": "// Write your JavaScript code here\nconsole.log('Hello from TINA Coding Practice!');\n",
    },
    "sql": {
        "id": "sql",
        "name": "SQL",
        "ext": "sql",
        "runner_type": "browser_sqljs",
        "runner_label": "In-memory SQLite (browser WASM)",
        "highlight_key": "sql",
        "piston_lang": "sqlite3",
        "default_code": "SELECT 'Hello SQL' AS greeting;\n",
    },
    "c": {
        "id": "c",
        "name": "C",
        "ext": "c",
        "runner_type": "remote_sandbox",
        "runner_label": "Remote sandbox (configure CODING_EXECUTION_PROVIDER_URL)",
        "highlight_key": "c",
        "piston_lang": "c",
        "default_code": "#include <stdio.h>\n\nint main(void) {\n    printf(\"Hello, C!\\n\");\n    return 0;\n}\n",
    },
    "cpp": {
        "id": "cpp",
        "name": "C++",
        "ext": "cpp",
        "runner_type": "remote_sandbox",
        "runner_label": "Remote sandbox (configure CODING_EXECUTION_PROVIDER_URL)",
        "highlight_key": "cpp",
        "piston_lang": "c++",
        "default_code": "#include <iostream>\n\nint main() {\n    std::cout << \"Hello, C++!\" << std::endl;\n    return 0;\n}\n",
    },
    "java": {
        "id": "java",
        "name": "Java",
        "ext": "java",
        "runner_type": "remote_sandbox",
        "runner_label": "Remote sandbox (configure CODING_EXECUTION_PROVIDER_URL)",
        "highlight_key": "java",
        "piston_lang": "java",
        "default_code": "public class Main {\n    public static void main(String[] args) {\n        System.out.println(\"Hello, Java!\");\n    }\n}\n",
    },
}

LANGUAGE_ORDER = ["python", "c", "cpp", "java", "javascript", "sql"]


# Each problem defines real executable test cases (stdin -> expected_stdout, or SQL seed + expected rows)
PROBLEMS: List[Dict[str, Any]] = [
    # ==================== PYTHON ====================
    {
        "id": "py-learn-loops",
        "language": "python",
        "mode": "learn",
        "level": "Beginner",
        "topic": "Loops & Iteration",
        "title": "Understand Python for Loops",
        "description": "A `for` loop repeats actions for each item in a sequence such as a list or `range()`. Read integer N and print numbers from 1 to N, one per line.",
        "lesson": {
            "concept": "Use `for i in range(1, n + 1):` because `range(start, stop)` stops *before* `stop`.",
            "example": "for i in range(1, 4):\n    print(i)\n# Output:\n# 1\n# 2\n# 3",
            "checkpoint": "What is the last number printed by `range(1, 5)`?",
        },
        "starter_code": "n = int(input().strip())\n# Print numbers 1 to n, one per line\n",
        "hints": [
            "Read the integer into `n` using `int(input().strip())`.",
            "Use `range(1, n + 1)` so `n` itself is included.",
            "Inside the loop, call `print(i)`.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "3", "expected": "1\n2\n3", "hidden": False},
            {"id": "tc2", "input": "5", "expected": "1\n2\n3\n4\n5", "hidden": False},
            {"id": "tc3", "input": "1", "expected": "1", "hidden": True},
        ],
        "expected_complexity": "Time: O(N), Space: O(1)",
    },
    {
        "id": "py-practice-sum-even",
        "language": "python",
        "mode": "practice",
        "level": "Beginner",
        "topic": "Conditionals & Math",
        "title": "Sum of Even Numbers",
        "description": "Given an integer N on a single line, print the sum of all even integers from 1 to N inclusive.",
        "starter_code": "n = int(input().strip())\n# Compute and print the sum of even numbers from 1 to n\n",
        "hints": [
            "Initialize `total = 0` before looping.",
            "An integer `i` is even when `i % 2 == 0`.",
            "Or step directly by 2: `sum(range(2, n + 1, 2))`.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "6", "expected": "12", "hidden": False},
            {"id": "tc2", "input": "10", "expected": "30", "hidden": False},
            {"id": "tc3", "input": "1", "expected": "0", "hidden": True},
            {"id": "tc4", "input": "100", "expected": "2550", "hidden": True},
        ],
        "expected_complexity": "Time: O(N) loop or O(1) formula, Space: O(1)",
    },
    {
        "id": "py-practice-palindrome",
        "language": "python",
        "mode": "practice",
        "level": "Intermediate",
        "topic": "Strings",
        "title": "Case-Insensitive Palindrome Check",
        "description": "Read a string and print `YES` if it reads the same forward and backward (ignoring letter case and spaces), otherwise print `NO`.",
        "starter_code": "text = input()\n# Clean text and print YES or NO\n",
        "hints": [
            "Remove spaces with `.replace(' ', '')` and convert to lowercase with `.lower()`.",
            "Compare the cleaned string to its reverse `s[::-1]`.",
            "Print `'YES'` when equal, else `'NO'`.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "Race Car", "expected": "YES", "hidden": False},
            {"id": "tc2", "input": "python", "expected": "NO", "hidden": False},
            {"id": "tc3", "input": "Never odd or even", "expected": "YES", "hidden": True},
        ],
        "expected_complexity": "Time: O(N), Space: O(N)",
    },
    {
        "id": "py-debug-factorial",
        "language": "python",
        "mode": "debug",
        "level": "Beginner",
        "topic": "Debugging & Loops",
        "title": "Fix the Broken Factorial",
        "description": "The starter program tries to compute N! (factorial of N), but it has TWO classic bugs causing wrong output. Fix it so it passes all test cases.",
        "starter_code": "n = int(input().strip())\nresult = 0\nfor i in range(1, n):\n    result *= i\nprint(result)\n",
        "hints": [
            "What happens when you repeatedly multiply by a variable initialized to `0`?",
            "Look carefully at the upper bound of `range(1, n)` — is `n` included?",
            "Start `result = 1` and loop over `range(1, n + 1)`.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "5", "expected": "120", "hidden": False},
            {"id": "tc2", "input": "0", "expected": "1", "hidden": False},
            {"id": "tc3", "input": "6", "expected": "720", "hidden": True},
        ],
        "expected_complexity": "Time: O(N), Space: O(1)",
    },
    {
        "id": "py-challenge-fizzbuzz",
        "language": "python",
        "mode": "challenge",
        "level": "Beginner",
        "topic": "Control Flow",
        "title": "Daily Challenge: Smart FizzBuzz",
        "description": "Given N, print lines from 1 to N: `FizzBuzz` if divisible by 3 and 5, `Fizz` if by 3, `Buzz` if by 5, otherwise the number.",
        "starter_code": "n = int(input().strip())\n# Write your FizzBuzz loop\n",
        "hints": [
            "Check divisibility by BOTH 3 and 5 (`i % 15 == 0`) BEFORE checking 3 or 5 alone.",
            "Use `if / elif / elif / else` so only one line prints per number.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "5", "expected": "1\n2\nFizz\n4\nBuzz", "hidden": False},
            {"id": "tc2", "input": "15", "expected": "1\n2\nFizz\n4\nBuzz\nFizz\n7\n8\nFizz\nBuzz\n11\nFizz\n13\n14\nFizzBuzz", "hidden": True},
        ],
        "expected_complexity": "Time: O(N), Space: O(1)",
    },
    {
        "id": "py-interview-two-sum",
        "language": "python",
        "mode": "interview",
        "level": "Intermediate",
        "topic": "Hash Maps & Arrays",
        "title": "Two Sum Indices",
        "description": "Line 1 has space-separated integers. Line 2 has target integer T. Print the 0-based indices `i j` (with `i < j`) of the unique pair that sums to T.",
        "interview_followups": [
            "How would you solve this in O(N) time instead of O(N^2)?",
            "What if the input array is already sorted?",
            "How would you handle duplicate numbers or no valid pair?",
        ],
        "starter_code": "nums = list(map(int, input().split()))\ntarget = int(input().strip())\n# Print the two indices separated by a space\n",
        "hints": [
            "A brute-force nested loop works, but a dictionary lets you check complements in O(1).",
            "For each `(index, num)`, check if `target - num` is already in `seen`.",
            "Print `f'{seen[need]} {index}'` once found.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "2 7 11 15\n9", "expected": "0 1", "hidden": False},
            {"id": "tc2", "input": "3 2 4\n6", "expected": "1 2", "hidden": False},
            {"id": "tc3", "input": "3 3\n6", "expected": "0 1", "hidden": True},
        ],
        "expected_complexity": "Time: O(N), Space: O(N)",
    },
    {
        "id": "py-project-grade-tracker",
        "language": "python",
        "mode": "project",
        "level": "Beginner",
        "topic": "Mini Project",
        "title": "Student Grade Analyzer CLI",
        "description": "Build a clean Python script that reads student marks, computes average, highest, lowest, and assigns a letter grade (A/B/C/D/F).",
        "starter_code": "# Student Grade Analyzer\nmarks = [82, 91, 74, 68, 95]\n# Step 1: Compute average, max, min\n# Step 2: Write a helper function grade_letter(score)\n# Step 3: Print a clean report\n",
        "hints": [
            "Use built-in `sum()`, `len()`, `max()`, and `min()` safely after checking `marks` is non-empty.",
            "Keep grading thresholds inside a reusable `grade_letter(score)` function.",
        ],
        "milestones": [
            "Store student names and scores in a dictionary",
            "Compute class average, highest, and lowest marks safely",
            "Implement grade_letter(score) function with clear thresholds",
            "Format and print a readable summary table",
        ],
        "test_cases": [],
        "expected_complexity": "Time: O(N), Space: O(N)",
    },

    # ==================== JAVASCRIPT ====================
    {
        "id": "js-learn-arrays",
        "language": "javascript",
        "mode": "learn",
        "level": "Beginner",
        "topic": "Arrays & Map/Filter",
        "title": "Filtering Arrays with JavaScript",
        "description": "Learn `.filter()` and `.reduce()`. Given space-separated integers via `input`, print only the even numbers separated by spaces.",
        "lesson": {
            "concept": "`arr.filter(fn)` returns a new array containing only items where `fn` returns `true`.",
            "example": "const nums = [1, 2, 3, 4];\nconsole.log(nums.filter(n => n % 2 === 0).join(' ')); // 2 4",
            "checkpoint": "Does `.filter()` mutate the original array?",
        },
        "starter_code": "// `input` is a global string containing stdin\nconst nums = input.trim().split(/\\s+/).map(Number);\n// Print only even numbers separated by spaces\n",
        "hints": [
            "Filter with `nums.filter(n => n % 2 === 0)`.",
            "Join the result with `.join(' ')` and pass to `console.log(...)`.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "1 2 3 4 5 6", "expected": "2 4 6", "hidden": False},
            {"id": "tc2", "input": "7 8 10 11", "expected": "8 10", "hidden": False},
            {"id": "tc3", "input": "1 3 5", "expected": "", "hidden": True},
        ],
        "expected_complexity": "Time: O(N), Space: O(N)",
    },
    {
        "id": "js-practice-word-count",
        "language": "javascript",
        "mode": "practice",
        "level": "Beginner",
        "topic": "Strings",
        "title": "Count Words Safely",
        "description": "Given a line of text in `input`, print the number of words separated by spaces. Return `0` for blank lines.",
        "starter_code": "function countWords(text) {\n  // Return word count\n}\nconsole.log(countWords(input));\n",
        "hints": [
            "Trim leading and trailing spaces first with `text.trim()`.",
            "If the trimmed string is empty, return `0`.",
            "Split on `/\\s+/` to handle multiple spaces cleanly.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "learn one step at a time", "expected": "6", "hidden": False},
            {"id": "tc2", "input": "   hello   world  ", "expected": "2", "hidden": False},
            {"id": "tc3", "input": "   ", "expected": "0", "hidden": True},
        ],
        "expected_complexity": "Time: O(N), Space: O(N)",
    },
    {
        "id": "js-debug-equality",
        "language": "javascript",
        "mode": "debug",
        "level": "Beginner",
        "topic": "Scope & Loops",
        "title": "Fix the Off-by-One Maximum",
        "description": "This function should print the largest number in `input`, including when ALL numbers are negative. Fix the bug!",
        "starter_code": "const nums = input.trim().split(/\\s+/).map(Number);\nlet best = 0;\nfor (let i = 0; i <= nums.length; i++) {\n  if (nums[i] > best) best = nums[i];\n}\nconsole.log(best);\n",
        "hints": [
            "What happens if all inputs are negative (e.g., `-5 -2 -9`) and `best` starts at `0`?",
            "Also check the loop condition: `i <= nums.length` reads `undefined` at the end.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "3 9 2 7", "expected": "9", "hidden": False},
            {"id": "tc2", "input": "-5 -2 -9", "expected": "-2", "hidden": False},
            {"id": "tc3", "input": "-100", "expected": "-100", "hidden": True},
        ],
        "expected_complexity": "Time: O(N), Space: O(1)",
    },
    {
        "id": "js-challenge-anagram",
        "language": "javascript",
        "mode": "challenge",
        "level": "Intermediate",
        "topic": "Hash Maps & Strings",
        "title": "Valid Anagram Checker",
        "description": "Input contains two lowercase words on separate lines. Print `true` if they are anagrams, otherwise `false`.",
        "starter_code": "const [a = '', b = ''] = input.trim().split(/\\r?\\n/).map(s => s.trim());\n// Print true or false\n",
        "hints": [
            "First check if `a.length !== b.length` -> immediately false.",
            "Sort characters (`s.split('').sort().join('')`) or use a frequency object.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "listen\nsilent", "expected": "true", "hidden": False},
            {"id": "tc2", "input": "hello\nworld", "expected": "false", "hidden": False},
            {"id": "tc3", "input": "rat\ncar", "expected": "false", "hidden": True},
        ],
        "expected_complexity": "Time: O(N) with freq map, O(N log N) sorting",
    },
    {
        "id": "js-interview-unique",
        "language": "javascript",
        "mode": "interview",
        "level": "Intermediate",
        "topic": "Sets & Hash Maps",
        "title": "First Non-Repeating Character",
        "description": "Given a string in `input`, print the first character that appears exactly once, or `-1` if none exists.",
        "interview_followups": [
            "Why is a two-pass frequency map O(N) while nested `indexOf`/`lastIndexOf` is O(N^2)?",
            "How would you handle Unicode surrogate pairs?",
        ],
        "starter_code": "const s = input.trim();\n// Print first unique char or -1\n",
        "hints": [
            "Build a character count map in the first loop.",
            "Loop through `s` a second time and print the first char with count `1`.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "swiss", "expected": "w", "hidden": False},
            {"id": "tc2", "input": "aabbcc", "expected": "-1", "hidden": False},
            {"id": "tc3", "input": "leetcode", "expected": "l", "hidden": True},
        ],
        "expected_complexity": "Time: O(N), Space: O(K)",
    },
    {
        "id": "js-project-pomodoro",
        "language": "javascript",
        "mode": "project",
        "level": "Intermediate",
        "topic": "Mini Project",
        "title": "Study Focus Timer Logic",
        "description": "Design a clean JavaScript state machine for a Pomodoro focus timer (start, pause, reset, session counter).",
        "starter_code": "function createTimer(workMinutes = 25) {\n  let seconds = workMinutes * 60;\n  return {\n    format() {\n      const m = String(Math.floor(seconds / 60)).padStart(2, '0');\n      const s = String(seconds % 60).padStart(2, '0');\n      return `${m}:${s}`;\n    },\n  };\n}\nconsole.log(createTimer(25).format());\n",
        "hints": ["Store running state explicitly so double-starting never creates two intervals."],
        "milestones": [
            "Format MM:SS display cleanly",
            "Add start() and pause() methods preventing duplicate timers",
            "Add reset() returning to initial duration",
            "Track completed focus sessions count",
        ],
        "test_cases": [],
        "expected_complexity": "Time: O(1) per tick",
    },

    # ==================== SQL ====================
    {
        "id": "sql-learn-select",
        "language": "sql",
        "mode": "learn",
        "level": "Beginner",
        "topic": "SELECT & WHERE",
        "title": "Filter High-Scoring Students",
        "description": "Query the `students` table (`id, name, branch, marks`) to return `name` and `marks` for students with `marks >= 80`, ordered by `marks DESC`.",
        "lesson": {
            "concept": "Use `SELECT` for columns, `WHERE` to filter rows, and `ORDER BY ... DESC` to sort highest first.",
            "example": "SELECT name, marks FROM students WHERE marks >= 80 ORDER BY marks DESC;",
            "checkpoint": "Which clause filters rows before sorting?",
        },
        "sql_seed": "CREATE TABLE students (id INTEGER, name TEXT, branch TEXT, marks INTEGER);\nINSERT INTO students VALUES (1,'Ananya','CSE',92),(2,'Ravi','ECE',74),(3,'Meera','CSE',85),(4,'Kiran','Agri',79),(5,'Divya','AIML',88);",
        "starter_code": "SELECT name, marks\nFROM students\n-- Filter marks >= 80 and order by marks descending\n;\n",
        "hints": [
            "Add `WHERE marks >= 80` before ordering.",
            "Add `ORDER BY marks DESC` at the end.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "", "expected": "Ananya | 92\nDivya | 88\nMeera | 85", "hidden": False},
        ],
        "expected_complexity": "Full scan O(N) or indexed O(log N + K)",
    },
    {
        "id": "sql-practice-groupby",
        "language": "sql",
        "mode": "practice",
        "level": "Intermediate",
        "topic": "GROUP BY & Aggregates",
        "title": "Average Marks per Branch",
        "description": "Return each `branch` and its rounded average marks (`ROUND(AVG(marks), 1)`) ordered alphabetically by `branch`.",
        "sql_seed": "CREATE TABLE students (id INTEGER, name TEXT, branch TEXT, marks INTEGER);\nINSERT INTO students VALUES (1,'A','CSE',90),(2,'B','CSE',80),(3,'C','ECE',70),(4,'D','ECE',75),(5,'E','AIML',88);",
        "starter_code": "SELECT branch, ROUND(AVG(marks), 1) AS avg_marks\nFROM students\n-- Group and order by branch\n;\n",
        "hints": [
            "Add `GROUP BY branch` when mixing non-aggregated and aggregate columns.",
            "Sort with `ORDER BY branch ASC`.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "", "expected": "AIML | 88.0\nCSE | 85.0\nECE | 72.5", "hidden": False},
        ],
        "expected_complexity": "Time: O(N log B) grouping",
    },
    {
        "id": "sql-debug-having",
        "language": "sql",
        "mode": "debug",
        "level": "Intermediate",
        "topic": "WHERE vs HAVING",
        "title": "Fix Aggregate Filter Error",
        "description": "This query tries to find branches with more than 1 student, but `WHERE COUNT(*) > 1` fails in SQL. Fix it!",
        "sql_seed": "CREATE TABLE students (id INTEGER, name TEXT, branch TEXT);\nINSERT INTO students VALUES (1,'A','CSE'),(2,'B','CSE'),(3,'C','ECE'),(4,'D','AIML'),(5,'E','AIML');",
        "starter_code": "SELECT branch, COUNT(*) AS total\nFROM students\nWHERE COUNT(*) > 1\nGROUP BY branch\nORDER BY branch;\n",
        "hints": [
            "`WHERE` filters rows BEFORE grouping, so it cannot use `COUNT(*)`.",
            "Move the condition to `HAVING COUNT(*) > 1` AFTER `GROUP BY branch`.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "", "expected": "AIML | 2\nCSE | 2", "hidden": False},
        ],
        "expected_complexity": "Time: O(N log B)",
    },
    {
        "id": "sql-interview-join",
        "language": "sql",
        "mode": "interview",
        "level": "Intermediate",
        "topic": "JOINs",
        "title": "Students Without Submissions",
        "description": "Given `students(id, name)` and `submissions(id, student_id, score)`, list the `name` of students who have NO submissions, ordered alphabetically.",
        "interview_followups": [
            "Compare `LEFT JOIN ... WHERE IS NULL` vs `NOT EXISTS` vs `NOT IN` (watch out for NULLs!).",
        ],
        "sql_seed": "CREATE TABLE students (id INTEGER, name TEXT);\nCREATE TABLE submissions (id INTEGER, student_id INTEGER, score INTEGER);\nINSERT INTO students VALUES (1,'Asha'),(2,'Bhanu'),(3,'Charan'),(4,'Deepa');\nINSERT INTO submissions VALUES (1,1,95),(2,3,80);",
        "starter_code": "SELECT s.name\nFROM students s\n-- Find students with no matching row in submissions\nORDER BY s.name;\n",
        "hints": [
            "Use `LEFT JOIN submissions sub ON sub.student_id = s.id`.",
            "Filter unmatched rows with `WHERE sub.id IS NULL`.",
        ],
        "test_cases": [
            {"id": "tc1", "input": "", "expected": "Bhanu\nDeepa", "hidden": False},
        ],
        "expected_complexity": "Hash/index anti-join O(N + M)",
    },
    {
        "id": "sql-project-library",
        "language": "sql",
        "mode": "project",
        "level": "Intermediate",
        "topic": "Schema Design",
        "title": "College Library Database Schema",
        "description": "Design normalized tables (`books`, `members`, `loans`) with primary/foreign keys and write analytics queries for overdue books.",
        "sql_seed": "CREATE TABLE books (id INTEGER PRIMARY KEY, title TEXT, copies INTEGER);\nINSERT INTO books VALUES (1,'Clean Code',3),(2,'CLRS Algorithms',2);",
        "starter_code": "SELECT title, copies FROM books ORDER BY title;\n",
        "hints": ["Use foreign keys linking `loans.book_id -> books.id` and `loans.member_id -> members.id`."],
        "milestones": [
            "Define books, members, and loans tables with keys",
            "Insert sample records safely",
            "Query currently borrowed books using JOIN",
            "Find top 3 most-borrowed books with GROUP BY",
        ],
        "test_cases": [],
        "expected_complexity": "Normalized 3NF schema",
    },

    # ==================== C ====================
    {
        "id": "c-practice-reverse",
        "language": "c",
        "mode": "practice",
        "level": "Beginner",
        "topic": "Strings & Pointers",
        "title": "Sum of Two Integers",
        "description": "Read two integers from standard input and print their sum followed by a newline.",
        "starter_code": "#include <stdio.h>\n\nint main(void) {\n    int a, b;\n    if (scanf(\"%d %d\", &a, &b) == 2) {\n        // Print a + b\n    }\n    return 0;\n}\n",
        "hints": ["Use `printf(\"%d\\n\", a + b);`.", "Always check `scanf` return value for safety."],
        "test_cases": [
            {"id": "tc1", "input": "4 7", "expected": "11", "hidden": False},
            {"id": "tc2", "input": "-3 10", "expected": "7", "hidden": True},
        ],
        "expected_complexity": "Time: O(1), Space: O(1)",
    },
    {
        "id": "c-debug-bounds",
        "language": "c",
        "mode": "debug",
        "level": "Intermediate",
        "topic": "Arrays & Memory",
        "title": "Fix Array Out-of-Bounds Bug",
        "description": "This C loop writes one element past the end of `arr[5]`. Fix the loop bound and compute the sum accurately (expected: 15).",
        "starter_code": "#include <stdio.h>\n\nint main(void) {\n    int arr[5] = {1, 2, 3, 4, 5};\n    int sum = 0;\n    for (int i = 0; i <= 5; i++) {\n        sum += arr[i];\n    }\n    printf(\"%d\\n\", sum);\n    return 0;\n}\n",
        "hints": ["Valid indices for `arr[5]` are `0` through `4` (`i < 5`)."],
        "test_cases": [
            {"id": "tc1", "input": "", "expected": "15", "hidden": False},
        ],
        "expected_complexity": "Time: O(N), Space: O(1)",
    },

    # ==================== C++ ====================
    {
        "id": "cpp-practice-vector-max",
        "language": "cpp",
        "mode": "practice",
        "level": "Beginner",
        "topic": "STL Vectors",
        "title": "Maximum Element in Vector",
        "description": "Read integer N followed by N integers. Print the maximum value.",
        "starter_code": "#include <iostream>\n#include <vector>\n\nint main() {\n    int n;\n    std::cin >> n;\n    std::vector<int> a(n);\n    for (int i = 0; i < n; ++i) std::cin >> a[i];\n    // Find and print the maximum\n    return 0;\n}\n",
        "hints": ["Initialize `int mx = a[0];` and update whenever `x > mx`."],
        "test_cases": [
            {"id": "tc1", "input": "4\n3 9 2 7", "expected": "9", "hidden": False},
            {"id": "tc2", "input": "3\n-5 -2 -9", "expected": "-2", "hidden": True},
        ],
        "expected_complexity": "Time: O(N), Space: O(N)",
    },
    {
        "id": "cpp-interview-binary-search",
        "language": "cpp",
        "mode": "interview",
        "level": "Intermediate",
        "topic": "Binary Search",
        "title": "Classic Binary Search",
        "description": "Read N, then N sorted integers, then target T. Print the 0-based index of T, or `-1` if absent.",
        "interview_followups": [
            "Why should we write `mid = lo + (hi - lo) / 2` instead of `(lo + hi) / 2`?",
        ],
        "starter_code": "#include <iostream>\n#include <vector>\n\nint main() {\n    int n, target;\n    std::cin >> n;\n    std::vector<int> a(n);\n    for (int i = 0; i < n; ++i) std::cin >> a[i];\n    std::cin >> target;\n    // Implement binary search\n    return 0;\n}\n",
        "hints": ["Maintain `lo = 0, hi = n - 1` while `lo <= hi`."],
        "test_cases": [
            {"id": "tc1", "input": "5\n1 3 5 7 9\n7", "expected": "3", "hidden": False},
            {"id": "tc2", "input": "4\n2 4 6 8\n5", "expected": "-1", "hidden": True},
        ],
        "expected_complexity": "Time: O(log N), Space: O(1)",
    },

    # ==================== JAVA ====================
    {
        "id": "java-practice-reverse",
        "language": "java",
        "mode": "practice",
        "level": "Beginner",
        "topic": "Strings & OOP",
        "title": "Reverse a String",
        "description": "Read one line from stdin and print the reversed string.",
        "starter_code": "import java.util.Scanner;\n\npublic class Main {\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n        String s = sc.hasNextLine() ? sc.nextLine() : \"\";\n        // Reverse and print s\n    }\n}\n",
        "hints": ["`new StringBuilder(s).reverse().toString()` reverses in O(N) time."],
        "test_cases": [
            {"id": "tc1", "input": "TINA", "expected": "ANIT", "hidden": False},
            {"id": "tc2", "input": "java", "expected": "avaj", "hidden": True},
        ],
        "expected_complexity": "Time: O(N), Space: O(N)",
    },
    {
        "id": "java-challenge-prime",
        "language": "java",
        "mode": "challenge",
        "level": "Intermediate",
        "topic": "Number Theory",
        "title": "Prime Number Checker",
        "description": "Read integer N. Print `PRIME` if N is prime, otherwise `NOT PRIME`.",
        "starter_code": "import java.util.Scanner;\n\npublic class Main {\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n        int n = sc.nextInt();\n        // Check if n is prime\n    }\n}\n",
        "hints": ["Numbers <= 1 are not prime. Check divisors only up to `i * i <= n`."],
        "test_cases": [
            {"id": "tc1", "input": "17", "expected": "PRIME", "hidden": False},
            {"id": "tc2", "input": "1", "expected": "NOT PRIME", "hidden": False},
            {"id": "tc3", "input": "25", "expected": "NOT PRIME", "hidden": True},
        ],
        "expected_complexity": "Time: O(sqrt(N)), Space: O(1)",
    },
]

PROBLEMS_BY_ID: Dict[str, Dict[str, Any]] = {p["id"]: p for p in PROBLEMS}


def list_languages() -> List[Dict[str, Any]]:
    return [dict(LANGUAGES[lid]) for lid in LANGUAGE_ORDER if lid in LANGUAGES]


def get_daily_challenge(today: Optional[date] = None) -> Dict[str, Any]:
    """Deterministically pick today's daily challenge from challenge/practice problems."""
    pool = [p for p in PROBLEMS if p["mode"] in ("challenge", "practice") and p.get("test_cases")]
    target_date = today or date.today()
    idx = target_date.toordinal() % len(pool)
    return _public_problem(pool[idx])


def _public_problem(problem: Dict[str, Any], include_hidden: bool = False) -> Dict[str, Any]:
    copy = {k: v for k, v in problem.items() if k not in ("hints", "test_cases")}
    copy["hints_count"] = len(problem.get("hints", []))
    tcs = problem.get("test_cases", [])
    if include_hidden:
        copy["test_cases"] = tcs
    else:
        copy["test_cases"] = [tc for tc in tcs if not tc.get("hidden")]
        copy["hidden_test_count"] = sum(1 for tc in tcs if tc.get("hidden"))
    return copy


def filter_problems(
    language: Optional[str] = None,
    mode: Optional[str] = None,
    level: Optional[str] = None,
    topic: Optional[str] = None,
) -> List[Dict[str, Any]]:
    results = []
    lang_f = (language or "").strip().lower()
    mode_f = (mode or "").strip().lower()
    level_f = (level or "").strip().lower()
    topic_f = (topic or "").strip().lower()

    for p in PROBLEMS:
        if lang_f and lang_f != "all" and p["language"] != lang_f:
            continue
        if mode_f and mode_f != "all" and p["mode"] != mode_f:
            continue
        if level_f and level_f != "all" and p["level"].lower() != level_f:
            continue
        if topic_f and topic_f not in p["topic"].lower():
            continue
        results.append(_public_problem(p))
    return results


def get_problem(problem_id: str, include_hidden: bool = False) -> Optional[Dict[str, Any]]:
    p = PROBLEMS_BY_ID.get(str(problem_id or "").strip())
    return _public_problem(p, include_hidden=include_hidden) if p else None


def get_progressive_hint(problem_id: str, level: int = 1) -> Optional[str]:
    p = PROBLEMS_BY_ID.get(str(problem_id or "").strip())
    if not p:
        return None
    hints = p.get("hints", [])
    if not hints:
        return None
    idx = max(0, min(int(level) - 1, len(hints) - 1))
    return hints[idx]
