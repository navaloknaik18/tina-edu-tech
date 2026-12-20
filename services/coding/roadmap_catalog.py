"""Language-specific 6-level coding roadmaps, prerequisites, and short concept assessments.

Python, C, C++, Java, JavaScript, and SQL each maintain completely independent
topic dependency graphs so mastery in one language never implies mastery in another.
"""

from typing import Any, Dict, List, Optional

ROADMAPS: Dict[str, List[Dict[str, Any]]] = {
    "python": [
        {
            "level": 1, "level_title": "Fundamentals",
            "id": "py-fundamentals", "title": "Variables, Types, Operators & I/O",
            "difficulty": "Beginner", "prereqs": [],
            "concepts": ["Variables", "Data types", "Operators", "Input and output"],
            "problem_ids": ["py-practice-sum-even"],
            "resources": ["Python Official Tutorial: An Informal Introduction"],
        },
        {
            "level": 2, "level_title": "Control Flow",
            "id": "py-control-flow", "title": "Conditions, Loops & Debugging",
            "difficulty": "Beginner", "prereqs": ["py-fundamentals"],
            "concepts": ["Conditions", "For loops", "While loops", "Nested loops"],
            "problem_ids": ["py-learn-loops", "py-debug-factorial", "py-challenge-fizzbuzz"],
            "resources": ["Python Docs: More Control Flow Tools"],
        },
        {
            "level": 3, "level_title": "Data Structures",
            "id": "py-data-structures", "title": "Strings, Lists, Tuples, Sets & Dicts",
            "difficulty": "Intermediate", "prereqs": ["py-control-flow"],
            "concepts": ["Strings", "Lists", "Tuples", "Sets", "Dictionaries"],
            "problem_ids": ["py-practice-palindrome"],
            "resources": ["Python Docs: Data Structures"],
        },
        {
            "level": 4, "level_title": "Functions",
            "id": "py-functions", "title": "Arguments, Return Values, Recursion & Scope",
            "difficulty": "Intermediate", "prereqs": ["py-data-structures"],
            "concepts": ["Function arguments", "Return values", "Recursion", "Scope"],
            "problem_ids": ["py-project-grade-tracker"],
            "resources": ["Python Docs: Defining Functions"],
        },
        {
            "level": 5, "level_title": "Advanced Python",
            "id": "py-advanced", "title": "OOP, Exceptions, Files & Modules",
            "difficulty": "Advanced", "prereqs": ["py-functions"],
            "concepts": ["OOP", "Exception handling", "File handling", "Modules"],
            "problem_ids": ["py-project-grade-tracker"],
            "resources": ["Python Docs: Classes & Exceptions"],
        },
        {
            "level": 6, "level_title": "Problem Solving",
            "id": "py-algorithms", "title": "Searching, Sorting, Hash Maps & Big-O",
            "difficulty": "Advanced", "prereqs": ["py-data-structures", "py-functions"],
            "concepts": ["Searching", "Sorting", "Hash maps", "Complexity analysis"],
            "problem_ids": ["py-interview-two-sum"],
            "resources": ["Big-O Cheat Sheet & Algorithm Patterns"],
        },
    ],
    "c": [
        {
            "level": 1, "level_title": "C Foundations",
            "id": "c-basics", "title": "Types, printf/scanf & Operators",
            "difficulty": "Beginner", "prereqs": [],
            "concepts": ["Data types", "Format specifiers", "scanf/printf"],
            "problem_ids": ["c-practice-reverse"],
            "resources": ["cppreference C Language Reference"],
        },
        {
            "level": 2, "level_title": "Control Flow",
            "id": "c-control", "title": "Branching & Loops",
            "difficulty": "Beginner", "prereqs": ["c-basics"],
            "concepts": ["if/else", "switch", "for/while loops"],
            "problem_ids": ["c-practice-reverse"],
            "resources": ["C Control Statements Guide"],
        },
        {
            "level": 3, "level_title": "Arrays & Strings",
            "id": "c-arrays", "title": "Static Arrays, Bounds & Null-Terminated Strings",
            "difficulty": "Intermediate", "prereqs": ["c-control"],
            "concepts": ["Zero-indexing", "Buffer bounds", "char arrays"],
            "problem_ids": ["c-debug-bounds"],
            "resources": ["Secure C String Handling Notes"],
        },
        {
            "level": 4, "level_title": "Pointers & Memory",
            "id": "c-pointers", "title": "Addresses, Dereferencing & Dynamic Allocation",
            "difficulty": "Intermediate", "prereqs": ["c-arrays"],
            "concepts": ["Pointer arithmetic", "malloc/free", "Avoiding leaks"],
            "problem_ids": ["c-debug-bounds"],
            "resources": ["C Memory Management Basics"],
        },
        {
            "level": 5, "level_title": "Structs & File I/O",
            "id": "c-structs", "title": "Structures, typedef & FILE*",
            "difficulty": "Advanced", "prereqs": ["c-pointers"],
            "concepts": ["struct", "File streams", "Error checking"],
            "problem_ids": [],
            "resources": ["C Standard I/O Guide"],
        },
        {
            "level": 6, "level_title": "Systems & Algorithms",
            "id": "c-algorithms", "title": "Linked Lists, Searching & Complexity",
            "difficulty": "Advanced", "prereqs": ["c-pointers", "c-structs"],
            "concepts": ["Linked lists", "Binary search", "Memory layout"],
            "problem_ids": [],
            "resources": ["Data Structures in C"],
        },
    ],
    "cpp": [
        {
            "level": 1, "level_title": "C++ Basics",
            "id": "cpp-basics", "title": "cin/cout, Types & References",
            "difficulty": "Beginner", "prereqs": [],
            "concepts": ["Streams", "References", "const correctness"],
            "problem_ids": ["cpp-practice-vector-max"],
            "resources": ["learncpp.com Introduction"],
        },
        {
            "level": 2, "level_title": "Control Flow & Functions",
            "id": "cpp-control", "title": "Loops, Overloading & Pass-by-Reference",
            "difficulty": "Beginner", "prereqs": ["cpp-basics"],
            "concepts": ["Range-for", "Function overloading", "References"],
            "problem_ids": ["cpp-practice-vector-max"],
            "resources": ["learncpp.com Functions"],
        },
        {
            "level": 3, "level_title": "STL Containers",
            "id": "cpp-stl", "title": "vector, string, map, unordered_map & set",
            "difficulty": "Intermediate", "prereqs": ["cpp-control"],
            "concepts": ["std::vector", "Iterators", "Hash maps"],
            "problem_ids": ["cpp-practice-vector-max"],
            "resources": ["cppreference Containers Library"],
        },
        {
            "level": 4, "level_title": "OOP & RAII",
            "id": "cpp-oop", "title": "Classes, Constructors & Smart Pointers",
            "difficulty": "Intermediate", "prereqs": ["cpp-stl"],
            "concepts": ["Encapsulation", "RAII", "unique_ptr"],
            "problem_ids": [],
            "resources": ["Modern C++ Core Guidelines"],
        },
        {
            "level": 5, "level_title": "Searching & Sorting",
            "id": "cpp-search-sort", "title": "Binary Search, Two Pointers & std::sort",
            "difficulty": "Advanced", "prereqs": ["cpp-stl"],
            "concepts": ["Binary search", "Overflow-safe mid", "Custom comparators"],
            "problem_ids": ["cpp-interview-binary-search"],
            "resources": ["CP-Algorithms Binary Search"],
        },
        {
            "level": 6, "level_title": "Competitive Problem Solving",
            "id": "cpp-algorithms", "title": "Graphs, Trees & Dynamic Programming",
            "difficulty": "Advanced", "prereqs": ["cpp-search-sort", "cpp-oop"],
            "concepts": ["BFS/DFS", "DP memoization", "Time/space bounds"],
            "problem_ids": ["cpp-interview-binary-search"],
            "resources": ["CP-Algorithms Index"],
        },
    ],
    "java": [
        {
            "level": 1, "level_title": "Java Fundamentals",
            "id": "java-basics", "title": "JVM, Types, Scanner & Control Flow",
            "difficulty": "Beginner", "prereqs": [],
            "concepts": ["main method", "Primitive types", "Scanner I/O"],
            "problem_ids": ["java-practice-reverse"],
            "resources": ["Oracle Java Tutorials"],
        },
        {
            "level": 2, "level_title": "Strings & Methods",
            "id": "java-strings", "title": "String Immutability & StringBuilder",
            "difficulty": "Beginner", "prereqs": ["java-basics"],
            "concepts": ["StringBuilder", "equals vs ==", "Static methods"],
            "problem_ids": ["java-practice-reverse"],
            "resources": ["Java String API Reference"],
        },
        {
            "level": 3, "level_title": "Number Theory & Loops",
            "id": "java-math", "title": "Primes, Divisibility & Loop Optimization",
            "difficulty": "Intermediate", "prereqs": ["java-basics"],
            "concepts": ["sqrt(N) bound", "Modulo math", "Edge cases"],
            "problem_ids": ["java-challenge-prime"],
            "resources": ["Algorithmic Math Basics"],
        },
        {
            "level": 4, "level_title": "Object-Oriented Design",
            "id": "java-oop", "title": "Classes, Inheritance, Interfaces & Polymorphism",
            "difficulty": "Intermediate", "prereqs": ["java-strings"],
            "concepts": ["Encapsulation", "Interfaces", "Abstract classes"],
            "problem_ids": [],
            "resources": ["Java OOP Concepts"],
        },
        {
            "level": 5, "level_title": "Collections Framework",
            "id": "java-collections", "title": "List, Set, Map & Generics",
            "difficulty": "Advanced", "prereqs": ["java-oop"],
            "concepts": ["ArrayList", "HashMap", "Generics"],
            "problem_ids": [],
            "resources": ["Java Collections Guide"],
        },
        {
            "level": 6, "level_title": "Exceptions & Testing",
            "id": "java-engineering", "title": "Exception Handling, Streams & JUnit",
            "difficulty": "Advanced", "prereqs": ["java-collections"],
            "concepts": ["try-with-resources", "Streams API", "Unit testing"],
            "problem_ids": [],
            "resources": ["Modern Java Engineering Guide"],
        },
    ],
    "javascript": [
        {
            "level": 1, "level_title": "JS Fundamentals",
            "id": "js-basics", "title": "let/const, Types, Strings & Template Literals",
            "difficulty": "Beginner", "prereqs": [],
            "concepts": ["let/const", "=== equality", "String methods"],
            "problem_ids": ["js-practice-word-count"],
            "resources": ["MDN JavaScript First Steps"],
        },
        {
            "level": 2, "level_title": "Loops & Debugging",
            "id": "js-control", "title": "Iteration, Off-by-One Bugs & Scope",
            "difficulty": "Beginner", "prereqs": ["js-basics"],
            "concepts": ["for loops", "Loop bounds", "Negative edge cases"],
            "problem_ids": ["js-debug-equality"],
            "resources": ["MDN Loops and Iteration"],
        },
        {
            "level": 3, "level_title": "Arrays & Functional Methods",
            "id": "js-arrays", "title": "map, filter, reduce & Immutability",
            "difficulty": "Intermediate", "prereqs": ["js-control"],
            "concepts": ["Array.filter", "Array.map", "Pure functions"],
            "problem_ids": ["js-learn-arrays"],
            "resources": ["MDN Array Reference"],
        },
        {
            "level": 4, "level_title": "Hash Maps & Strings",
            "id": "js-maps", "title": "Objects, Map, Set & Frequency Counting",
            "difficulty": "Intermediate", "prereqs": ["js-arrays"],
            "concepts": ["Map/Set", "Frequency counts", "Anagrams"],
            "problem_ids": ["js-challenge-anagram", "js-interview-unique"],
            "resources": ["MDN Keyed Collections"],
        },
        {
            "level": 5, "level_title": "Closures & State",
            "id": "js-closures", "title": "Closures, Timers & Async/Await",
            "difficulty": "Advanced", "prereqs": ["js-arrays"],
            "concepts": ["Closures", "State machines", "Promises/async"],
            "problem_ids": ["js-project-pomodoro"],
            "resources": ["MDN Closures & Promises"],
        },
        {
            "level": 6, "level_title": "Interview Problem Solving",
            "id": "js-interviews", "title": "Patterns, Performance & Edge Cases",
            "difficulty": "Advanced", "prereqs": ["js-maps", "js-closures"],
            "concepts": ["Two-pass O(N)", "Unicode edge cases", "Big-O"],
            "problem_ids": ["js-interview-unique"],
            "resources": ["JavaScript Algorithms Guide"],
        },
    ],
    "sql": [
        {
            "level": 1, "level_title": "Querying Basics",
            "id": "sql-select", "title": "SELECT, WHERE & ORDER BY",
            "difficulty": "Beginner", "prereqs": [],
            "concepts": ["SELECT", "WHERE", "ORDER BY DESC"],
            "problem_ids": ["sql-learn-select"],
            "resources": ["SQLite Query Language Docs"],
        },
        {
            "level": 2, "level_title": "Aggregations",
            "id": "sql-agg", "title": "COUNT, AVG, SUM & GROUP BY",
            "difficulty": "Intermediate", "prereqs": ["sql-select"],
            "concepts": ["GROUP BY", "AVG/ROUND", "Aggregates"],
            "problem_ids": ["sql-practice-groupby"],
            "resources": ["SQLite Aggregate Functions"],
        },
        {
            "level": 3, "level_title": "Filtering Groups",
            "id": "sql-having", "title": "WHERE vs HAVING Debugging",
            "difficulty": "Intermediate", "prereqs": ["sql-agg"],
            "concepts": ["Execution order", "HAVING", "Debugging queries"],
            "problem_ids": ["sql-debug-having"],
            "resources": ["SQL Logical Query Order"],
        },
        {
            "level": 4, "level_title": "Joins & Relationships",
            "id": "sql-joins", "title": "INNER/LEFT JOIN & Anti-Joins",
            "difficulty": "Intermediate", "prereqs": ["sql-select"],
            "concepts": ["LEFT JOIN", "NULL handling", "Anti-join"],
            "problem_ids": ["sql-interview-join"],
            "resources": ["Visual Explanation of SQL Joins"],
        },
        {
            "level": 5, "level_title": "Schema Design",
            "id": "sql-schema", "title": "Primary Keys, Foreign Keys & 3NF",
            "difficulty": "Advanced", "prereqs": ["sql-joins", "sql-agg"],
            "concepts": ["Normalization", "Constraints", "Indexes"],
            "problem_ids": ["sql-project-library"],
            "resources": ["Database Normalization Basics"],
        },
        {
            "level": 6, "level_title": "Query Optimization",
            "id": "sql-opt", "title": "Subqueries, CTEs & Indexing Strategy",
            "difficulty": "Advanced", "prereqs": ["sql-schema"],
            "concepts": ["CTEs", "EXPLAIN QUERY PLAN", "Composite indexes"],
            "problem_ids": [],
            "resources": ["SQLite Query Planner Notes"],
        },
    ],
}

# Short authoritative topic assessments (answer keys stay strictly server-side!)
ASSESSMENTS: Dict[str, List[Dict[str, Any]]] = {
    "py-control-flow": [
        {
            "id": "q1", "kind": "output_prediction",
            "prompt": "What does `list(range(1, 5))` produce in Python?",
            "options": ["[1, 2, 3, 4, 5]", "[1, 2, 3, 4]", "[0, 1, 2, 3, 4]", "[1, 5]"],
            "answer": 1,
            "explanation": "`range(start, stop)` includes `start` and stops right before `stop`.",
        },
        {
            "id": "q2", "kind": "debugging",
            "prompt": "A factorial loop starts with `result = 0` and multiplies `result *= i`. What will it always print?",
            "options": ["n!", "1", "0", "TypeError"],
            "answer": 2,
            "explanation": "Multiplying any number by 0 keeps the result 0; initialize factorial accumulators to 1.",
        },
        {
            "id": "q3", "kind": "conceptual",
            "prompt": "In FizzBuzz, why must `i % 15 == 0` be checked before `i % 3 == 0`?",
            "options": ["It is faster", "Otherwise multiples of 15 match `% 3 == 0` first and print only Fizz", "Python requires descending order", "Modulo fails on 3 first"],
            "answer": 1,
            "explanation": "An `if/elif` chain stops at the first matching condition.",
        },
    ],
    "py-fundamentals": [
        {
            "id": "q1", "kind": "conceptual",
            "prompt": "Which operator returns the remainder after integer division in Python?",
            "options": ["/", "//", "%", "**"],
            "answer": 2,
            "explanation": "`%` is modulo; e.g., `6 % 2 == 0` checks evenness.",
        },
        {
            "id": "q2", "kind": "output_prediction",
            "prompt": "What is printed by `print(int('7') + 3)`?",
            "options": ["73", "10", "TypeError", "'10'"],
            "answer": 1,
            "explanation": "`int('7')` converts the string to integer 7 before adding 3.",
        },
    ],
    "js-control": [
        {
            "id": "q1", "kind": "debugging",
            "prompt": "In `for (let i = 0; i <= arr.length; i++)`, what is `arr[arr.length]`?",
            "options": ["The last element", "0", "undefined", "null"],
            "answer": 2,
            "explanation": "Array indices run from `0` to `arr.length - 1`; use `< arr.length`.",
        },
        {
            "id": "q2", "kind": "conceptual",
            "prompt": "To find the maximum of an array that might contain only negative numbers, initialize `best` to:",
            "options": ["0", "arr[0]", "arr.length", "1"],
            "answer": 1,
            "explanation": "Starting at 0 fails for inputs like `[-5, -2, -9]` where 0 is larger than every item.",
        },
    ],
    "sql-having": [
        {
            "id": "q1", "kind": "debugging",
            "prompt": "Why does `WHERE COUNT(*) > 1` fail in SQL?",
            "options": ["COUNT cannot compare with 1", "WHERE runs before GROUP BY aggregates are computed", "GROUP BY must be uppercase", "SQLite forbids COUNT"],
            "answer": 1,
            "explanation": "Use `HAVING COUNT(*) > 1` after `GROUP BY` to filter aggregated groups.",
        },
        {
            "id": "q2", "kind": "conceptual",
            "prompt": "Which clause executes LAST among these three?",
            "options": ["WHERE", "GROUP BY", "ORDER BY"],
            "answer": 2,
            "explanation": "Logical order: FROM -> WHERE -> GROUP BY -> HAVING -> SELECT -> ORDER BY.",
        },
    ],
}


def get_language_roadmap(language: str) -> List[Dict[str, Any]]:
    return [dict(node) for node in ROADMAPS.get(str(language or "").strip().lower(), [])]


def get_topic_node(language: str, topic_id: str) -> Optional[Dict[str, Any]]:
    for node in ROADMAPS.get(str(language or "").strip().lower(), []):
        if node["id"] == topic_id:
            return dict(node)
    return None


def find_topics_for_problem(language: str, problem_id: str) -> List[str]:
    lang = str(language or "").strip().lower()
    matched = [
        node["id"]
        for node in ROADMAPS.get(lang, [])
        if problem_id in node.get("problem_ids", [])
    ]
    if matched:
        return matched
    nodes = ROADMAPS.get(lang, [])
    return [nodes[0]["id"]] if nodes else []


def get_assessment_questions(topic_id: str, include_answers: bool = False) -> List[Dict[str, Any]]:
    qs = ASSESSMENTS.get(str(topic_id or "").strip(), [])
    if not qs:
        # Provide a safe fallback check for topics without custom items yet
        return []
    if include_answers:
        return [dict(q) for q in qs]
    return [
        {k: v for k, v in q.items() if k not in ("answer", "explanation")}
        for q in qs
    ]
