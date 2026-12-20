"""Structured 16-topic DSA Learning Centre catalog for TINA AI Coding Arena.

Every topic includes:
- Simple explanation
- Interactive visualizer key (when applicable)
- Code example
- Linked arena/practice exercises
- Conceptual checkpoint question (answer kept server-side if graded)
- Difficulty level & prerequisites
"""

from typing import Any, Dict, List, Optional

DSA_TOPICS: List[Dict[str, Any]] = [
    {
        "id": "arrays",
        "title": "Arrays",
        "difficulty": "Beginner",
        "prereqs": [],
        "visualizer": "binary_search",
        "explanation": "Arrays store elements in contiguous memory positions indexed from 0, enabling O(1) random access.",
        "visual_example": "[ 10 | 20 | 30 | 40 ] -> index 0, 1, 2, 3",
        "code_example": "nums = [10, 20, 30, 40]\nprint(nums[2])  # O(1) access -> 30",
        "problem_ids": ["py-practice-sum-even", "cpp-practice-vector-max", "js-debug-equality"],
        "conceptual_questions": [
            "Why is accessing arr[i] O(1) regardless of array length?",
            "Why is inserting at the front of an array O(N)?",
        ],
    },
    {
        "id": "strings",
        "title": "Strings",
        "difficulty": "Beginner",
        "prereqs": ["arrays"],
        "visualizer": None,
        "explanation": "Strings are ordered sequences of characters. In Python, Java, and JavaScript they are immutable, so repeated concatenation inside loops can be O(N^2).",
        "visual_example": "'T I N A' -> indices 0..3, reverse: 'A N I T'",
        "code_example": "s = 'Race Car'.replace(' ', '').lower()\nprint(s == s[::-1])  # True",
        "problem_ids": ["py-practice-palindrome", "js-practice-word-count", "java-practice-reverse"],
        "conceptual_questions": [
            "Why is StringBuilder preferred over += in Java loops?",
            "How do two pointers check a palindrome in O(1) extra space?",
        ],
    },
    {
        "id": "linked-lists",
        "title": "Linked Lists",
        "difficulty": "Beginner",
        "prereqs": ["arrays"],
        "visualizer": "linked_list",
        "explanation": "Linked lists chain nodes containing a value and a pointer/reference to the next node, allowing O(1) insertion/deletion when you hold the node reference.",
        "visual_example": "HEAD -> [10|•] -> [20|•] -> [30|null]",
        "code_example": "class Node:\n    def __init__(self, val, next=None):\n        self.val, self.next = val, next",
        "problem_ids": [],
        "conceptual_questions": [
            "Compare array vs linked list for random access vs head insertion.",
            "How does Floyd's slow/fast pointer algorithm detect a cycle?",
        ],
    },
    {
        "id": "stacks",
        "title": "Stacks",
        "difficulty": "Beginner",
        "prereqs": ["arrays"],
        "visualizer": "stack_queue",
        "explanation": "Stacks follow LIFO (Last-In, First-Out). Push and pop both operate at the top in O(1) time—ideal for undo history, bracket matching, and DFS.",
        "visual_example": "TOP -> [30] [20] [10] (pop removes 30)",
        "code_example": "stack = []\nstack.append(10)\nstack.append(20)\nprint(stack.pop())  # 20",
        "problem_ids": [],
        "conceptual_questions": [
            "Why is a stack ideal for validating balanced parentheses?",
            "What happens if you pop from an empty stack?",
        ],
    },
    {
        "id": "queues",
        "title": "Queues",
        "difficulty": "Beginner",
        "prereqs": ["arrays"],
        "visualizer": "stack_queue",
        "explanation": "Queues follow FIFO (First-In, First-Out). Enqueue adds to the rear and dequeue removes from the front—essential for BFS and task scheduling.",
        "visual_example": "FRONT <- [10] [20] [30] <- REAR",
        "code_example": "from collections import deque\nq = deque([10, 20])\nprint(q.popleft())  # O(1) -> 10",
        "problem_ids": [],
        "conceptual_questions": [
            "Why use collections.deque instead of list.pop(0) in Python?",
            "How can two stacks simulate a queue?",
        ],
    },
    {
        "id": "hash-tables",
        "title": "Hash Tables",
        "difficulty": "Intermediate",
        "prereqs": ["arrays"],
        "visualizer": None,
        "explanation": "Hash tables map keys to array buckets using a hash function, delivering average O(1) lookup, insertion, and frequency counting.",
        "visual_example": "key 'cat' -> hash() % size -> bucket[2] -> count: 1",
        "code_example": "seen = {}\nfor i, x in enumerate([2, 7, 11]):\n    if 9 - x in seen: print(seen[9 - x], i)\n    seen[x] = i",
        "problem_ids": ["py-interview-two-sum", "js-challenge-anagram", "js-interview-unique"],
        "conceptual_questions": [
            "What is a hash collision and two common ways to resolve it?",
            "When can hash table lookup degrade from O(1) to O(N)?",
        ],
    },
    {
        "id": "recursion",
        "title": "Recursion",
        "difficulty": "Intermediate",
        "prereqs": ["stacks"],
        "visualizer": "recursion",
        "explanation": "Recursion solves a problem by calling itself on smaller subproblems until hitting a base case. Each call lives on the call stack.",
        "visual_example": "fact(3) -> 3 * fact(2) -> 2 * fact(1) -> 1",
        "code_example": "def fact(n):\n    return 1 if n <= 1 else n * fact(n - 1)",
        "problem_ids": ["py-debug-factorial"],
        "conceptual_questions": [
            "What happens if a recursive function lacks a reachable base case?",
            "What is the space complexity of recursive factorial(n)?",
        ],
    },
    {
        "id": "searching",
        "title": "Searching",
        "difficulty": "Beginner",
        "prereqs": ["arrays"],
        "visualizer": "binary_search",
        "explanation": "Linear search scans every element in O(N). On sorted data, Binary Search halves the search range each step to achieve O(log N).",
        "visual_example": "[1, 3, 5, 7, 9] -> mid=5 < 7 -> search right half [7, 9]",
        "code_example": "lo, hi = 0, len(a) - 1\nwhile lo <= hi:\n    mid = lo + (hi - lo) // 2",
        "problem_ids": ["cpp-interview-binary-search"],
        "conceptual_questions": [
            "Why must the input be sorted for standard binary search?",
            "Why prefer lo + (hi - lo) // 2 in fixed-width integer languages?",
        ],
    },
    {
        "id": "sorting",
        "title": "Sorting",
        "difficulty": "Intermediate",
        "prereqs": ["arrays", "recursion"],
        "visualizer": "sorting",
        "explanation": "Simple sorts (Bubble, Selection, Insertion) run in O(N^2). Divide-and-conquer sorts (Merge, Quick) achieve O(N log N) average time.",
        "visual_example": "[5, 2, 4, 1] -> [2, 5, 1, 4] -> [1, 2, 4, 5]",
        "code_example": "# Built-in Timsort (O(N log N) stable)\nnums = sorted([5, 2, 4, 1])",
        "problem_ids": ["js-challenge-anagram"],
        "conceptual_questions": [
            "What does it mean for a sorting algorithm to be stable?",
            "Compare Merge Sort vs Quick Sort worst-case time and extra space.",
        ],
    },
    {
        "id": "trees",
        "title": "Trees",
        "difficulty": "Intermediate",
        "prereqs": ["recursion", "queues"],
        "visualizer": "tree_traversal",
        "explanation": "Trees are acyclic hierarchical graphs rooted at a single node. Depth-first traversals (Pre/In/Post-order) use recursion; Breadth-first uses a queue.",
        "visual_example": "    1\n   / \\\n  2   3\n / \\\n4   5",
        "code_example": "def inorder(node):\n    if not node: return\n    inorder(node.left); print(node.val); inorder(node.right)",
        "problem_ids": [],
        "conceptual_questions": [
            "Which traversal prints nodes level by level?",
            "What is the height of a single-node tree vs a balanced tree of N nodes?",
        ],
    },
    {
        "id": "bst",
        "title": "Binary Search Trees",
        "difficulty": "Intermediate",
        "prereqs": ["trees", "searching"],
        "visualizer": "tree_traversal",
        "explanation": "A BST maintains Left < Root < Right at every node, giving O(log N) search/insert when balanced and sorted output during Inorder traversal.",
        "visual_example": "    8\n   / \\\n  3   10  (Inorder: 3, 8, 10)",
        "code_example": "def search_bst(node, target):\n    if not node or node.val == target: return node\n    return search_bst(node.left if target < node.val else node.right, target)",
        "problem_ids": [],
        "conceptual_questions": [
            "Why does inserting sorted keys into a naive BST degrade search to O(N)?",
            "How do AVL or Red-Black trees prevent skewness?",
        ],
    },
    {
        "id": "heaps",
        "title": "Heaps & Priority Queues",
        "difficulty": "Intermediate",
        "prereqs": ["trees"],
        "visualizer": "tree_traversal",
        "explanation": "A binary heap is a complete binary tree stored in an array where every parent is <= children (min-heap) or >= children (max-heap). Top is O(1), push/pop O(log N).",
        "visual_example": "Min-Heap: [1, 3, 5, 7, 9] -> smallest always at index 0",
        "code_example": "import heapq\nh = [5, 1, 3]\nheapq.heapify(h)\nprint(heapq.heappop(h))  # 1",
        "problem_ids": [],
        "conceptual_questions": [
            "How do you find the K largest elements in O(N log K) using a min-heap?",
            "What are the array indices of left/right children of index i?",
        ],
    },
    {
        "id": "graphs",
        "title": "Graphs",
        "difficulty": "Advanced",
        "prereqs": ["queues", "stacks", "hash-tables"],
        "visualizer": "graph_traversal",
        "explanation": "Graphs model arbitrary networks of vertices and edges (directed or undirected). BFS finds shortest unweighted paths; DFS explores connected components and cycles.",
        "visual_example": "A -- B -- D\n|    |\nC -- E",
        "code_example": "adj = {'A': ['B','C'], 'B': ['A','D'], 'C': ['A','E'], 'D': ['B'], 'E': ['C']}",
        "problem_ids": [],
        "conceptual_questions": [
            "Why must BFS/DFS track a visited set in graphs unlike trees?",
            "When would you choose an adjacency list over an adjacency matrix?",
        ],
    },
    {
        "id": "greedy",
        "title": "Greedy Algorithms",
        "difficulty": "Intermediate",
        "prereqs": ["sorting"],
        "visualizer": None,
        "explanation": "Greedy algorithms make the locally optimal choice at each step (often after sorting), hoping to reach a global optimum—proven by exchange arguments.",
        "visual_example": "Activity Selection: always pick earliest finishing non-overlapping interval",
        "code_example": "intervals.sort(key=lambda iv: iv[1])  # sort by end time",
        "problem_ids": [],
        "conceptual_questions": [
            "Give one example where Greedy succeeds and one where it fails (e.g., arbitrary coin denominations).",
            "What proof technique validates a greedy strategy?",
        ],
    },
    {
        "id": "dp",
        "title": "Dynamic Programming",
        "difficulty": "Advanced",
        "prereqs": ["recursion", "arrays"],
        "visualizer": "recursion",
        "explanation": "DP solves problems with overlapping subproblems and optimal substructure by storing subproblem answers (top-down memoization or bottom-up tabulation).",
        "visual_example": "fib(n) = fib(n-1) + fib(n-2) cached in dp[0..n] -> O(N) instead of O(2^N)",
        "code_example": "dp = [0, 1]\nfor i in range(2, 10): dp.append(dp[-1] + dp[-2])",
        "problem_ids": [],
        "conceptual_questions": [
            "What two properties must a problem satisfy for Dynamic Programming to apply?",
            "Contrast memoization vs tabulation trade-offs.",
        ],
    },
    {
        "id": "backtracking",
        "title": "Backtracking",
        "difficulty": "Advanced",
        "prereqs": ["recursion"],
        "visualizer": "recursion",
        "explanation": "Backtracking explores candidates incrementally via DFS and prunes invalid partial paths early (undoing choices on return)—ideal for subsets, permutations, and N-Queens.",
        "visual_example": "choose -> explore -> unchoose (revert state)",
        "code_example": "def subsets(nums, i=0, path=[]):\n    if i == len(nums): res.append(path[:]); return\n    subsets(nums, i+1, path); path.append(nums[i]); subsets(nums, i+1, path); path.pop()",
        "problem_ids": [],
        "conceptual_questions": [
            "Why must you undo (pop) the last choice after the recursive call returns?",
            "How does pruning improve backtracking runtime in practice?",
        ],
    },
]

DSA_BY_ID: Dict[str, Dict[str, Any]] = {t["id"]: t for t in DSA_TOPICS}


def list_dsa_topics(difficulty: Optional[str] = None) -> List[Dict[str, Any]]:
    diff = (difficulty or "").strip().lower()
    if diff and diff != "all":
        return [dict(t) for t in DSA_TOPICS if t["difficulty"].lower() == diff]
    return [dict(t) for t in DSA_TOPICS]


def get_dsa_topic(topic_id: str) -> Optional[Dict[str, Any]]:
    t = DSA_BY_ID.get(str(topic_id or "").strip().lower())
    return dict(t) if t else None
