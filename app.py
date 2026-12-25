"""Practice Lab: a local-first Python, SQL, and multi-language coding practice app."""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import smtplib
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from runner import (
    SEED_EMPLOYEES,
    available_runtimes,
    execute,
    execute_terminal_command,
    run_python_dsa,
    run_readonly_sql,
)

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "practice.db"
ASSET_VERSION = "20261225-v2"

app = Flask(__name__)
app.secret_key = os.environ.get("PRACTICE_LAB_SECRET") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_NAME="practice_lab_session",
    MAX_CONTENT_LENGTH=256 * 1024,
)

DSA_PROBLEMS = [
    {
        "id": "two-sum",
        "title": "Two Sum",
        "difficulty": "Easy",
        "topic": "Arrays and hash maps",
        "function": "two_sum",
        "prompt": "Return the indices of two values in nums that add up to target. Assume exactly one solution and do not reuse the same element twice.",
        "starter": "def two_sum(nums, target):\n    # Return a pair of indices [i, j]\n    pass\n",
        "examples": [
            {"input": "nums = [2, 7, 11, 15], target = 9", "output": "[0, 1]", "explanation": "nums[0] + nums[1] = 2 + 7 = 9."},
            {"input": "nums = [3, 2, 4], target = 6", "output": "[1, 2]", "explanation": "Avoid reusing index 0 (3 + 3); indices 1 and 2 sum to 6."},
        ],
        "constraints": [
            "Return a list of two distinct indices in ascending order.",
            "Numbers may be negative or duplicated (e.g., [3, 3] with target 6).",
        ],
        "tests": [
            ("two_sum([2, 7, 11, 15], 9)", [0, 1]),
            ("two_sum([3, 2, 4], 6)", [1, 2]),
            ("two_sum([3, 3], 6)", [0, 1]),
            ("two_sum([-4, 1, 7, 10], 6)", [0, 3]),
        ],
        "hints": [
            "Instead of checking every pair in O(n^2), think about what value you need to pair with the current number.",
            "Store each seen number's index in a dictionary: `seen[value] = index`. Before inserting, check if `target - value` is already in `seen`.",
        ],
        "hint": "Store each number's index in a dictionary. For each number, look for target minus that number.",
        "complexity": {
            "time": "O(n)",
            "space": "O(n)",
            "note": "One pass through the list with constant-time dictionary lookups.",
        },
        "solution": (
            "def two_sum(nums, target):\n"
            "    seen = {}\n"
            "    for index, value in enumerate(nums):\n"
            "        complement = target - value\n"
            "        if complement in seen:\n"
            "            return [seen[complement], index]\n"
            "        seen[value] = index\n"
            "    return []\n"
        ),
    },
    {
        "id": "valid-palindrome",
        "title": "Valid Palindrome",
        "difficulty": "Easy",
        "topic": "Strings and two pointers",
        "function": "is_palindrome",
        "prompt": "Return True when text reads the same forwards and backwards after ignoring spaces, punctuation, and letter case.",
        "starter": "def is_palindrome(text):\n    # Return True or False\n    pass\n",
        "examples": [
            {"input": "text = 'A man, a plan, a canal: Panama'", "output": "True", "explanation": "Cleaned text is 'amanaplanacanalpanama'."},
            {"input": "text = 'hello'", "output": "False", "explanation": "'hello' reversed is 'olleh'."},
        ],
        "constraints": [
            "Keep only letters and digits (`char.isalnum()`), compared case-insensitively.",
            "An empty string or string with only punctuation is considered a palindrome (True).",
        ],
        "tests": [
            ("is_palindrome('A man, a plan, a canal: Panama')", True),
            ("is_palindrome('hello')", False),
            ("is_palindrome('   !!!  ')", True),
            ("is_palindrome('0P')", False),
        ],
        "hints": [
            "First decide which characters count: letters and digits only, ignoring case.",
            "Build a cleaned lowercase string (or move left/right pointers while skipping non-alphanumeric characters) and compare mirrored characters.",
        ],
        "hint": "Normalize to lowercase alphanumeric characters, then compare with the reversed string or use two pointers.",
        "complexity": {
            "time": "O(n)",
            "space": "O(1) with two pointers, or O(n) with a cleaned copy",
            "note": "Each character is inspected at most once.",
        },
        "solution": (
            "def is_palindrome(text):\n"
            "    left, right = 0, len(text) - 1\n"
            "    while left < right:\n"
            "        while left < right and not text[left].isalnum():\n"
            "            left += 1\n"
            "        while left < right and not text[right].isalnum():\n"
            "            right -= 1\n"
            "        if text[left].lower() != text[right].lower():\n"
            "            return False\n"
            "        left += 1\n"
            "        right -= 1\n"
            "    return True\n"
        ),
    },
    {
        "id": "binary-search",
        "title": "Binary Search",
        "difficulty": "Easy",
        "topic": "Searching",
        "function": "binary_search",
        "prompt": "Given a sorted list nums (ascending) and a target, return its index or -1 if it is not present. Aim for O(log n).",
        "starter": "def binary_search(nums, target):\n    # Return the target index or -1\n    pass\n",
        "examples": [
            {"input": "nums = [-3, 0, 4, 9, 12], target = 9", "output": "3", "explanation": "9 is at index 3."},
            {"input": "nums = [1, 2, 5], target = 3", "output": "-1", "explanation": "3 is not in nums."},
        ],
        "constraints": [
            "nums is sorted in ascending order and may be empty.",
            "Avoid off-by-one loops by updating left = mid + 1 and right = mid - 1.",
        ],
        "tests": [
            ("binary_search([-3, 0, 4, 9, 12], 9)", 3),
            ("binary_search([1, 2, 5], 3)", -1),
            ("binary_search([], 5)", -1),
            ("binary_search([7], 7)", 0),
        ],
        "hints": [
            "Track the active search interval with `left = 0` and `right = len(nums) - 1`.",
            "While `left <= right`, check `mid = (left + right) // 2`. Move `left` or `right` past `mid` when it does not match.",
        ],
        "hint": "Keep left and right bounds. Check the middle element and discard half the remaining range each iteration.",
        "complexity": {
            "time": "O(log n)",
            "space": "O(1)",
            "note": "Halving the search range each step keeps work logarithmic.",
        },
        "solution": (
            "def binary_search(nums, target):\n"
            "    left, right = 0, len(nums) - 1\n"
            "    while left <= right:\n"
            "        mid = (left + right) // 2\n"
            "        if nums[mid] == target:\n"
            "            return mid\n"
            "        if nums[mid] < target:\n"
            "            left = mid + 1\n"
            "        else:\n"
            "            right = mid - 1\n"
            "    return -1\n"
        ),
    },
    {
        "id": "reverse-string",
        "title": "Reverse a String",
        "difficulty": "Easy",
        "topic": "Strings",
        "function": "reverse_string",
        "prompt": "Return a new string with the characters in reverse order.",
        "starter": "def reverse_string(text):\n    # Return the reversed text\n    pass\n",
        "examples": [
            {"input": "text = 'hello'", "output": "'olleh'", "explanation": "Characters appear from last to first."},
            {"input": "text = ''", "output": "''", "explanation": "Reversing an empty string returns an empty string."},
        ],
        "constraints": [
            "Preserve case, spaces, and punctuation.",
            "Handle empty and single-character strings cleanly.",
        ],
        "tests": [
            ("reverse_string('hello')", "olleh"),
            ("reverse_string('')", ""),
            ("reverse_string('a')", "a"),
            ("reverse_string('Practice Lab')", "baL ecitcarP"),
        ],
        "hints": [
            "Python strings are immutable, so build and return a new string rather than mutating in place.",
            "Use slicing `text[::-1]` or join characters iterated with `reversed(text)`.",
        ],
        "hint": "Use slicing with a step of -1, or build the result from the end to the beginning.",
        "complexity": {
            "time": "O(n)",
            "space": "O(n)",
            "note": "Creating a reversed copy visits and allocates all n characters once.",
        },
        "solution": (
            "def reverse_string(text):\n"
            "    return text[::-1]\n"
        ),
    },
    {
        "id": "contains-duplicate",
        "title": "Contains Duplicate",
        "difficulty": "Easy",
        "topic": "Arrays and sets",
        "function": "contains_duplicate",
        "prompt": "Return True if any value appears more than once in the list, and False if all values are distinct.",
        "starter": "def contains_duplicate(numbers):\n    # Return True when a value repeats\n    pass\n",
        "examples": [
            {"input": "numbers = [1, 2, 3, 1]", "output": "True", "explanation": "1 appears twice."},
            {"input": "numbers = [1, 2, 3]", "output": "False", "explanation": "Every element is unique."},
        ],
        "constraints": [
            "An empty list or single-element list has no duplicates (False).",
            "Aim for better than O(n^2) nested loops.",
        ],
        "tests": [
            ("contains_duplicate([1, 2, 3, 1])", True),
            ("contains_duplicate([1, 2, 3])", False),
            ("contains_duplicate([])", False),
            ("contains_duplicate([0, -1, -1])", True),
        ],
        "hints": [
            "A set stores only unique items and supports O(1) average membership checks.",
            "Either compare `len(numbers) != len(set(numbers))` or add items to a `seen` set and return `True` as soon as a repeat appears.",
        ],
        "hint": "Compare the list length with the number of unique values in a set.",
        "complexity": {
            "time": "O(n)",
            "space": "O(n)",
            "note": "Tracking seen values in a hash set avoids pairwise comparisons.",
        },
        "solution": (
            "def contains_duplicate(numbers):\n"
            "    seen = set()\n"
            "    for number in numbers:\n"
            "        if number in seen:\n"
            "            return True\n"
            "        seen.add(number)\n"
            "    return False\n"
        ),
    },
    {
        "id": "max-subarray",
        "title": "Maximum Subarray",
        "difficulty": "Medium",
        "topic": "Arrays and dynamic programming",
        "function": "max_subarray",
        "prompt": "Return the largest sum from any non-empty contiguous subarray of numbers.",
        "starter": "def max_subarray(numbers):\n    # Return the largest contiguous sum\n    pass\n",
        "examples": [
            {"input": "numbers = [-2, 1, -3, 4, -1, 2, 1, -5, 4]", "output": "6", "explanation": "The subarray [4, -1, 2, 1] has the largest sum: 6."},
            {"input": "numbers = [-3, -1, -2]", "output": "-1", "explanation": "All values are negative, so the best non-empty subarray is [-1]."},
        ],
        "constraints": [
            "numbers always contains at least one integer.",
            "Do not initialize the running best to 0, or all-negative inputs will fail.",
        ],
        "tests": [
            ("max_subarray([-2, 1, -3, 4, -1, 2, 1, -5, 4])", 6),
            ("max_subarray([-3, -1, -2])", -1),
            ("max_subarray([5])", 5),
            ("max_subarray([1, 2, 3, 4])", 10),
        ],
        "hints": [
            "At each index, you have two choices: extend the previous subarray or start fresh at the current element.",
            "Use Kadane's algorithm: initialize `current = best = numbers[0]`, then for each remaining `num`, set `current = max(num, current + num)` and `best = max(best, current)`.",
        ],
        "hint": "Keep the best sum ending at the current position and the best sum seen overall.",
        "complexity": {
            "time": "O(n)",
            "space": "O(1)",
            "note": "Kadane's algorithm finds the optimal contiguous sum in one linear pass.",
        },
        "solution": (
            "def max_subarray(numbers):\n"
            "    current = best = numbers[0]\n"
            "    for number in numbers[1:]:\n"
            "        current = max(number, current + number)\n"
            "        best = max(best, current)\n"
            "    return best\n"
        ),
    },
    {
        "id": "first-unique-character",
        "title": "First Unique Character",
        "difficulty": "Easy",
        "topic": "Strings and hash maps",
        "function": "first_unique_character",
        "prompt": "Return the first character in text that occurs exactly once, or an empty string '' if every character repeats.",
        "starter": "def first_unique_character(text):\n    # Return the first non-repeating character or ''\n    pass\n",
        "examples": [
            {"input": "text = 'leetcode'", "output": "'l'", "explanation": "'l' appears once and comes before 't', 'c', 'o', 'd'."},
            {"input": "text = 'aabb'", "output": "''", "explanation": "No character has a frequency of 1."},
        ],
        "constraints": [
            "Comparison is case-sensitive ('A' and 'a' are different characters).",
            "Return '' for an empty string.",
        ],
        "tests": [
            ("first_unique_character('leetcode')", "l"),
            ("first_unique_character('aabb')", ""),
            ("first_unique_character('')", ""),
            ("first_unique_character('swiss')", "w"),
        ],
        "hints": [
            "Knowing whether a character is unique requires counting its occurrences across the entire string first.",
            "Do two passes: first count each character in a dictionary, then loop over `text` again and return the first character with count == 1.",
        ],
        "hint": "Count each character, then scan the text from left to right for a count of one.",
        "complexity": {
            "time": "O(n)",
            "space": "O(k) where k is the number of distinct characters",
            "note": "Two linear passes avoid O(n^2) repeated calls to text.count().",
        },
        "solution": (
            "def first_unique_character(text):\n"
            "    counts = {}\n"
            "    for char in text:\n"
            "        counts[char] = counts.get(char, 0) + 1\n"
            "    for char in text:\n"
            "        if counts[char] == 1:\n"
            "            return char\n"
            "    return ''\n"
        ),
    },
]

SQL_PROBLEMS = [
    {
        "id": "engineering-salaries",
        "title": "Engineering Salaries",
        "difficulty": "Easy",
        "topic": "Filtering & sorting",
        "prompt": "Return the names and salaries of employees in the Engineering department, ordered by salary from highest to lowest.",
        "starter": "SELECT name, salary\nFROM employees\n-- Add your filter and ordering\n",
        "expected_columns": ["name", "salary"],
        "expected": [("Asha", 120000), ("Mina", 105000), ("Ravi", 95000)],
        "constraints": [
            "Return columns in order: name, salary.",
            "Sort from highest salary to lowest (DESC).",
            "Submit a single read-only SELECT statement.",
        ],
        "hints": [
            "Use a WHERE clause to keep only rows where department matches 'Engineering'.",
            "Add `WHERE department = 'Engineering'` followed by `ORDER BY salary DESC`.",
        ],
        "hint": "Filter with WHERE department = 'Engineering', then sort with ORDER BY salary DESC.",
        "solution": "SELECT name, salary\nFROM employees\nWHERE department = 'Engineering'\nORDER BY salary DESC;",
    },
    {
        "id": "department-counts",
        "title": "Employee Count by Department",
        "difficulty": "Easy",
        "topic": "Aggregation & grouping",
        "prompt": "Return each department and its employee count, ordered alphabetically by department name.",
        "starter": "SELECT department, COUNT(*) AS employee_count\nFROM employees\n-- Group and order the results\n",
        "expected_columns": ["department", "employee_count"],
        "expected": [("Engineering", 3), ("Marketing", 2), ("Sales", 2)],
        "constraints": [
            "Return columns in order: department, employee count.",
            "Sort alphabetically by department (ASC).",
        ],
        "hints": [
            "Aggregate functions like COUNT(*) need a GROUP BY clause when paired with a non-aggregated column.",
            "Add `GROUP BY department ORDER BY department ASC`.",
        ],
        "hint": "Use GROUP BY department and ORDER BY department.",
        "solution": "SELECT department, COUNT(*) AS employee_count\nFROM employees\nGROUP BY department\nORDER BY department;",
    },
    {
        "id": "highest-salaries",
        "title": "High Earners",
        "difficulty": "Easy",
        "topic": "Numeric filtering & sorting",
        "prompt": "Return employee names and salaries of people earning at least 95000, from highest to lowest salary.",
        "starter": "SELECT name, salary\nFROM employees\n-- Add the salary filter and sort\n",
        "expected_columns": ["name", "salary"],
        "expected": [("Asha", 120000), ("Mina", 105000), ("Zara", 97000), ("Ravi", 95000)],
        "constraints": [
            "'At least 95000' is inclusive (salary >= 95000).",
            "Return columns in order: name, salary, sorted by salary DESC.",
        ],
        "hints": [
            "Use `>=` rather than `>` so employees earning exactly 95000 are included.",
            "Add `WHERE salary >= 95000 ORDER BY salary DESC`.",
        ],
        "hint": "Filter with WHERE salary >= 95000, then use ORDER BY salary DESC.",
        "solution": "SELECT name, salary\nFROM employees\nWHERE salary >= 95000\nORDER BY salary DESC;",
    },
    {
        "id": "sales-team",
        "title": "Sales Team",
        "difficulty": "Easy",
        "topic": "Filtering & alphabetical sort",
        "prompt": "Return the names of employees in Sales, ordered alphabetically.",
        "starter": "SELECT name\nFROM employees\n-- Filter to Sales and sort by name\n",
        "expected_columns": ["name"],
        "expected": [("Leo",), ("Zara",)],
        "constraints": [
            "Return only the name column.",
            "Sort alphabetically by name (ASC).",
        ],
        "hints": [
            "Filter rows to the 'Sales' department first.",
            "Add `WHERE department = 'Sales' ORDER BY name ASC`.",
        ],
        "hint": "Use WHERE department = 'Sales' and ORDER BY name.",
        "solution": "SELECT name\nFROM employees\nWHERE department = 'Sales'\nORDER BY name;",
    },
    {
        "id": "department-payroll",
        "title": "Department Payroll",
        "difficulty": "Medium",
        "topic": "Aggregation & SUM",
        "prompt": "Return each department and its total salary cost, ordered alphabetically by department name.",
        "starter": "SELECT department, SUM(salary) AS payroll\nFROM employees\n-- Group and order the results\n",
        "expected_columns": ["department", "payroll"],
        "expected": [("Engineering", 320000), ("Marketing", 179000), ("Sales", 179000)],
        "constraints": [
            "Return columns in order: department, total salary.",
            "Group rows by department and order alphabetically by department.",
        ],
        "hints": [
            "SUM(salary) totals salaries within each group defined by GROUP BY.",
            "Add `GROUP BY department ORDER BY department`.",
        ],
        "hint": "Group by department and calculate SUM(salary).",
        "solution": "SELECT department, SUM(salary) AS payroll\nFROM employees\nGROUP BY department\nORDER BY department;",
    },
]

LANGUAGE_TRACKS = [
    {"slug": "python", "name": "Python", "group": "Popular", "tone": "python"},
    {"slug": "javascript", "name": "JavaScript", "group": "Popular", "tone": "js"},
    {"slug": "java", "name": "Java", "group": "Popular", "tone": "java"},
    {"slug": "cpp", "name": "C++", "group": "Popular", "tone": "cpp"},
    {"slug": "c", "name": "C", "group": "Popular", "tone": "c"},
    {"slug": "csharp", "name": "C#", "group": "Popular", "tone": "csharp"},
    {"slug": "typescript", "name": "TypeScript", "group": "Popular", "tone": "ts"},
    {"slug": "go", "name": "Go", "group": "Popular", "tone": "go"},
    {"slug": "rust", "name": "Rust", "group": "Popular", "tone": "rust"},
    {"slug": "php", "name": "PHP", "group": "Web", "tone": "php"},
    {"slug": "ruby", "name": "Ruby", "group": "Web", "tone": "ruby"},
    {"slug": "swift", "name": "Swift", "group": "Mobile", "tone": "swift"},
    {"slug": "kotlin", "name": "Kotlin", "group": "Mobile", "tone": "kotlin"},
    {"slug": "dart", "name": "Dart", "group": "Mobile", "tone": "dart"},
    {"slug": "r", "name": "R", "group": "Data", "tone": "r"},
    {"slug": "matlab", "name": "MATLAB", "group": "Data", "tone": "matlab"},
    {"slug": "scala", "name": "Scala", "group": "Data", "tone": "scala"},
    {"slug": "perl", "name": "Perl", "group": "Other", "tone": "perl"},
    {"slug": "lua", "name": "Lua", "group": "Other", "tone": "lua"},
]

LANGUAGE_CHALLENGES = {
    "python": {"title": "Array Total", "prompt": "Write a function that returns the sum of the numbers in a list. Return 0 for an empty list.", "starter": "def array_total(numbers):\n    # return the total\n    pass\n", "hint": "Keep a running total, or use Python's built-in sum function."},
    "javascript": {"title": "Array Total", "prompt": "Write a function that receives an array of numbers and returns their total. Handle an empty array.", "starter": "function arrayTotal(numbers) {\n  // return the sum\n}\n", "hint": "Start with an accumulator of 0 and visit each number once."},
    "java": {"title": "Array Total", "prompt": "Write a method that receives an int array and returns the sum of its values.", "starter": "class Solution {\n    static int arrayTotal(int[] numbers) {\n        // return the sum\n        return 0;\n    }\n}\n", "hint": "Create an int accumulator, loop through the array, and add each value."},
    "cpp": {"title": "Array Total", "prompt": "Write a function that receives a vector of integers and returns their sum.", "starter": "#include <vector>\nint arrayTotal(const std::vector<int>& numbers) {\n    // return the sum\n    return 0;\n}\n", "hint": "Use an integer accumulator and a range-based for loop."},
    "c": {"title": "Array Total", "prompt": "Write a function that receives an integer array and its length, then returns the sum.", "starter": "int array_total(const int numbers[], int length) {\n    // return the sum\n    return 0;\n}\n", "hint": "Initialize a sum to zero and use a loop from index 0 to length - 1."},
    "csharp": {"title": "Array Total", "prompt": "Write a method that receives an array of integers and returns their sum.", "starter": "static int ArrayTotal(int[] numbers)\n{\n    // return the sum\n    return 0;\n}\n", "hint": "Use a foreach loop and an integer accumulator."},
    "typescript": {"title": "Array Total", "prompt": "Write a typed function that receives numbers and returns their total.", "starter": "function arrayTotal(numbers: number[]): number {\n  // return the sum\n  return 0;\n}\n", "hint": "Type the input as number[] and use reduce or a loop."},
    "go": {"title": "Array Total", "prompt": "Write a function that receives a slice of integers and returns their sum.", "starter": "func arrayTotal(numbers []int) int {\n    // return the sum\n    return 0\n}\n", "hint": "Use a for range loop and keep an int accumulator."},
    "rust": {"title": "Array Total", "prompt": "Write a function that receives a slice of i32 values and returns their sum.", "starter": "fn array_total(numbers: &[i32]) -> i32 {\n    // return the sum\n    0\n}\n", "hint": "Iterate over the slice and add each copied value to an i32 accumulator."},
    "php": {"title": "Array Total", "prompt": "Write a function that receives an array of numbers and returns their sum.", "starter": "<?php\nfunction arrayTotal(array $numbers): int {\n    // return the sum\n    return 0;\n}\n", "hint": "Initialize a sum and loop through the array with foreach."},
    "ruby": {"title": "Array Total", "prompt": "Write a method that receives an array of numbers and returns their sum.", "starter": "def array_total(numbers)\n  # return the sum\nend\n", "hint": "Ruby arrays provide a sum method; you can also use each with an accumulator."},
    "swift": {"title": "Array Total", "prompt": "Write a function that receives an array of Int and returns their sum.", "starter": "func arrayTotal(_ numbers: [Int]) -> Int {\n    // return the sum\n    return 0;\n}\n", "hint": "Use reduce(into: 0) or loop over each Int."},
    "kotlin": {"title": "Array Total", "prompt": "Write a function that receives a list of Int and returns their sum.", "starter": "fun arrayTotal(numbers: List<Int>): Int {\n    // return the sum\n    return 0\n}\n", "hint": "Kotlin collections provide sum(), or you can use a loop."},
    "dart": {"title": "Array Total", "prompt": "Write a function that receives a list of integers and returns their sum.", "starter": "int arrayTotal(List<int> numbers) {\n  // return the sum\n  return 0;\n}\n", "hint": "Loop over the list and add each value to an int accumulator."},
    "r": {"title": "Vector Total", "prompt": "Write an R function that receives a numeric vector and returns its sum.", "starter": "array_total <- function(numbers) {\n  # return the sum\n}\n", "hint": "R has a built-in sum() function that handles numeric vectors."},
    "matlab": {"title": "Vector Total", "prompt": "Write a MATLAB function that receives a vector and returns its sum.", "starter": "function total = arrayTotal(numbers)\n    % return the sum\nend\n", "hint": "Use MATLAB's sum function for a vector."},
    "scala": {"title": "Array Total", "prompt": "Write a Scala method that receives a sequence of Int and returns their sum.", "starter": "def arrayTotal(numbers: Seq[Int]): Int = {\n  // return the sum\n  0\n}\n", "hint": "Seq has a sum method; foldLeft is another useful option."},
    "perl": {"title": "Array Total", "prompt": "Write a Perl subroutine that receives a list of numbers and returns their sum.", "starter": "sub array_total {\n    my @numbers = @_;\n    # return the sum\n}\n", "hint": "Loop through @numbers and accumulate into a scalar variable."},
    "lua": {"title": "Array Total", "prompt": "Write a Lua function that receives a table of numbers and returns their sum.", "starter": "function array_total(numbers)\n    -- return the sum\nend\n", "hint": "Use ipairs(numbers) to visit each array value."},
}

LANGUAGE_ANSWER_SETS = {
    "python": [
        ("Array Total", "Return the sum of a list; return 0 when it is empty.", "def array_total(numbers):\n    return sum(numbers)", "sum() handles an empty list by returning 0."),
        ("Reverse Text", "Return a string with its characters in reverse order.", "def reverse_text(text):\n    return text[::-1]", "Slicing with a step of -1 creates a reversed string."),
        ("Count Evens", "Return how many numbers in a list are even.", "def count_evens(numbers):\n    return sum(number % 2 == 0 for number in numbers)", "A boolean is also an integer in Python: True counts as 1."),
    ],
    "javascript": [
        ("Array Total", "Return the sum of an array; return 0 when it is empty.", "function arrayTotal(numbers) {\n  return numbers.reduce((total, number) => total + number, 0);\n}", "Give reduce an initial value of 0 so empty arrays work."),
        ("Reverse Text", "Return a string with its characters in reverse order.", "function reverseText(text) {\n  return [...text].reverse().join('');\n}", "Spread into characters before reversing to handle Unicode code points better."),
        ("Count Evens", "Return how many numbers in an array are even.", "function countEvens(numbers) {\n  return numbers.filter(number => number % 2 === 0).length;\n}", "filter keeps values matching a condition; length gives the count."),
    ],
    "typescript": [
        ("Array Total", "Return the sum of a number array; return 0 when empty.", "function arrayTotal(numbers: number[]): number {\n  return numbers.reduce((total, number) => total + number, 0);\n}", "Annotate both the array and return value to make the contract clear."),
        ("Reverse Text", "Return a string with its characters in reverse order.", "function reverseText(text: string): string {\n  return [...text].reverse().join('');\n}", "The spread operator turns the string into an iterable character array."),
        ("Count Evens", "Count the even values in a number array.", "function countEvens(numbers: number[]): number {\n  return numbers.filter(number => number % 2 === 0).length;\n}", "filter returns a new array containing only values that pass the test."),
    ],
    "java": [
        ("Array Total", "Return the sum of an int array; an empty array sums to 0.", "static int arrayTotal(int[] numbers) {\n    int total = 0;\n    for (int number : numbers) total += number;\n    return total;\n}", "Use an accumulator and an enhanced for loop."),
        ("Reverse Text", "Return the input string with its characters reversed.", "static String reverseText(String text) {\n    return new StringBuilder(text).reverse().toString();\n}", "StringBuilder is mutable and provides a reverse operation."),
        ("Count Evens", "Count even values in an int array.", "static int countEvens(int[] numbers) {\n    int count = 0;\n    for (int number : numbers) if (number % 2 == 0) count++;\n    return count;\n}", "The remainder operator identifies even numbers when it equals zero."),
    ],
    "cpp": [
        ("Array Total", "Return the sum of an integer vector.", "int arrayTotal(const std::vector<int>& numbers) {\n    int total = 0;\n    for (int number : numbers) total += number;\n    return total;\n}", "Pass a vector by const reference to avoid copying it."),
        ("Reverse Text", "Return a copy of a string in reverse order.", "std::string reverseText(std::string text) {\n    std::reverse(text.begin(), text.end());\n    return text;\n}", "Include <algorithm>; reverse works on iterator ranges."),
        ("Count Evens", "Count even integers in a vector.", "int countEvens(const std::vector<int>& numbers) {\n    int count = 0;\n    for (int number : numbers) if (number % 2 == 0) ++count;\n    return count;\n}", "A range-based for loop visits each vector element once."),
    ],
    "c": [
        ("Array Total", "Sum an integer array of the supplied length.", "int array_total(const int numbers[], int length) {\n    int total = 0;\n    for (int i = 0; i < length; ++i) total += numbers[i];\n    return total;\n}", "Treat length zero as a valid empty array."),
        ("Reverse Text", "Reverse a null-terminated character array in place.", "#include <string.h>\nvoid reverse_text(char text[]) {\n    int left = 0, right = (int)strlen(text) - 1;\n    while (left < right) {\n        char temp = text[left]; text[left++] = text[right]; text[right--] = temp;\n    }\n}", "Swap the outside characters and move both indices toward the center."),
        ("Count Evens", "Count even integers in an array of the supplied length.", "int count_evens(const int numbers[], int length) {\n    int count = 0;\n    for (int i = 0; i < length; ++i) if (numbers[i] % 2 == 0) ++count;\n    return count;\n}", "Check the remainder for each value; zero-length input returns zero."),
    ],
    "csharp": [
        ("Array Total", "Sum an array of integers.", "static int ArrayTotal(int[] numbers) {\n    int total = 0;\n    foreach (int number in numbers) total += number;\n    return total;\n}", "Enumerable.Sum is another option when System.Linq is available."),
        ("Reverse Text", "Return the input string in reverse order.", "static string ReverseText(string text) {\n    char[] chars = text.ToCharArray();\n    Array.Reverse(chars);\n    return new string(chars);\n}", "Strings are immutable, so reverse a character array and build a new string."),
        ("Count Evens", "Count the even integers in an array.", "static int CountEvens(int[] numbers) {\n    int count = 0;\n    foreach (int number in numbers) if (number % 2 == 0) count++;\n    return count;\n}", "A foreach loop works with arrays and other enumerable collections."),
    ],
    "go": [
        ("Array Total", "Sum a slice of integers.", "func arrayTotal(numbers []int) int {\n    total := 0\n    for _, number := range numbers { total += number }\n    return total\n}", "The zero value of int makes an empty slice sum to zero."),
        ("Reverse Text", "Return the input text with its runes reversed.", "func reverseText(text string) string {\n    runes := []rune(text)\n    for left, right := 0, len(runes)-1; left < right; left, right = left+1, right-1 {\n        runes[left], runes[right] = runes[right], runes[left]\n    }\n    return string(runes)\n}", "Convert to runes so multibyte UTF-8 characters are handled as characters."),
        ("Count Evens", "Count even integers in a slice.", "func countEvens(numbers []int) int {\n    count := 0\n    for _, number := range numbers { if number%2 == 0 { count++ } }\n    return count\n}", "Range gives both the index and value; use _ when the index is not needed."),
    ],
    "rust": [
        ("Array Total", "Sum a slice of 32-bit integers.", "fn array_total(numbers: &[i32]) -> i32 {\n    numbers.iter().sum()\n}", "Iterator sum uses the integer zero as its starting value."),
        ("Reverse Text", "Return the input string with its characters reversed.", "fn reverse_text(text: &str) -> String {\n    text.chars().rev().collect()\n}", "Iterate over chars, not bytes, to preserve Unicode characters."),
        ("Count Evens", "Count even values in an integer slice.", "fn count_evens(numbers: &[i32]) -> usize {\n    numbers.iter().filter(|number| *number % 2 == 0).count()\n}", "filter borrows each item, so dereference it for the modulo check."),
    ],
    "php": [
        ("Array Total", "Return the sum of an array of integers.", "function arrayTotal(array $numbers): int {\n    return array_sum($numbers);\n}", "array_sum returns zero for an empty array."),
        ("Reverse Text", "Return a string with its characters reversed.", "function reverseText(string $text): string {\n    return strrev($text);\n}", "strrev is convenient for basic ASCII text; Unicode needs multibyte handling."),
        ("Count Evens", "Count the even integers in an array.", "function countEvens(array $numbers): int {\n    return count(array_filter($numbers, fn($n) => $n % 2 === 0));\n}", "array_filter keeps values that satisfy the callback."),
    ],
    "ruby": [
        ("Array Total", "Return the sum of an array of integers.", "def array_total(numbers)\n  numbers.sum\nend", "Array#sum returns zero for an empty array."),
        ("Reverse Text", "Return the input string reversed.", "def reverse_text(text)\n  text.reverse\nend", "Strings provide reverse without changing the original."),
        ("Count Evens", "Count the even integers in an array.", "def count_evens(numbers)\n  numbers.count(&:even?)\nend", "count accepts a predicate; even? reads clearly for this task."),
    ],
    "swift": [
        ("Array Total", "Return the sum of an Int array.", "func arrayTotal(_ numbers: [Int]) -> Int {\n    numbers.reduce(0, +)\n}", "reduce combines values from an initial total of zero."),
        ("Reverse Text", "Return the input string reversed.", "func reverseText(_ text: String) -> String {\n    String(text.reversed())\n}", "String(text.reversed()) creates a new String from the reversed view."),
        ("Count Evens", "Count even integers in an array.", "func countEvens(_ numbers: [Int]) -> Int {\n    numbers.filter { $0.isMultiple(of: 2) }.count\n}", "isMultiple(of:) expresses divisibility directly."),
    ],
    "kotlin": [
        ("Array Total", "Return the sum of a list of integers.", "fun arrayTotal(numbers: List<Int>): Int = numbers.sum()", "sum() returns zero for an empty list."),
        ("Reverse Text", "Return the input string reversed.", "fun reverseText(text: String): String = text.reversed()", "Kotlin's reversed() returns a new string."),
        ("Count Evens", "Count even integers in a list.", "fun countEvens(numbers: List<Int>): Int = numbers.count { it % 2 == 0 }", "count accepts a predicate and visits the list once."),
    ],
    "dart": [
        ("Array Total", "Return the sum of a list of integers.", "int arrayTotal(List<int> numbers) => numbers.fold(0, (total, n) => total + n);", "fold combines values using a starting value."),
        ("Reverse Text", "Return the input string reversed.", "String reverseText(String text) => String.fromCharCodes(text.runes.toList().reversed);", "Work with runes for Unicode, then rebuild the string."),
        ("Count Evens", "Count even integers in a list.", "int countEvens(List<int> numbers) => numbers.where((n) => n.isEven).length;", "where filters the iterable; length reports the number of matches."),
    ],
    "r": [
        ("Array Total", "Return the sum of a numeric vector.", "array_total <- function(numbers) {\n  sum(numbers)\n}", "sum(numeric(0)) returns zero."),
        ("Reverse Text", "Return a string with its characters reversed.", "reverse_text <- function(text) {\n  paste(rev(strsplit(text, '')[[1]]), collapse = '')\n}", "Split into characters, reverse the vector, then collapse it."),
        ("Count Evens", "Count even values in a numeric vector.", "count_evens <- function(numbers) {\n  sum(numbers %% 2 == 0)\n}", "The comparison produces logical values which sum as 1 and 0."),
    ],
    "matlab": [
        ("Array Total", "Return the sum of a numeric vector.", "function total = arrayTotal(numbers)\n    total = sum(numbers);\nend", "sum returns zero for an empty numeric vector."),
        ("Reverse Text", "Return the characters of a string in reverse order.", "function result = reverseText(text)\n    result = fliplr(text);\nend", "fliplr flips a row vector from left to right."),
        ("Count Evens", "Count even values in a numeric vector.", "function count = countEvens(numbers)\n    count = sum(mod(numbers, 2) == 0);\nend", "mod computes remainders elementwise for a vector."),
    ],
    "scala": [
        ("Array Total", "Return the sum of a sequence of integers.", "def arrayTotal(numbers: Seq[Int]): Int = numbers.sum", "Seq.sum handles the empty sequence."),
        ("Reverse Text", "Return the input string reversed.", "def reverseText(text: String): String = text.reverse", "String reverse returns a new value."),
        ("Count Evens", "Count even values in a sequence.", "def countEvens(numbers: Seq[Int]): Int = numbers.count(_ % 2 == 0)", "count takes a predicate and does not need an intermediate collection."),
    ],
    "perl": [
        ("Array Total", "Return the sum of a list of integers.", "sub array_total {\n    my $total = 0;\n    $total += $_ for @_;\n    return $total;\n}", "Initialize to zero so an empty argument list works."),
        ("Reverse Text", "Return a string with its characters reversed.", "sub reverse_text {\n    return scalar reverse($_[0]);\n}", "scalar forces reverse to operate on a string, not a list."),
        ("Count Evens", "Count even integers in a list.", "sub count_evens {\n    my $count = 0;\n    $count++ for grep { $_ % 2 == 0 } @_;\n    return $count;\n}", "grep selects matching values; the loop counts them."),
    ],
    "lua": [
        ("Array Total", "Return the sum of values in a Lua table.", "function array_total(numbers)\n    local total = 0\n    for _, number in ipairs(numbers) do total = total + number end\n    return total\nend", "ipairs iterates the sequence portion of a table."),
        ("Reverse Text", "Return the input string reversed.", "function reverse_text(text)\n    return string.reverse(text)\nend", "string.reverse is the built-in byte-level reverse."),
        ("Count Evens", "Count even values in an array-style table.", "function count_evens(numbers)\n    local count = 0\n    for _, number in ipairs(numbers) do\n        if number % 2 == 0 then count = count + 1 end\n    end\n    return count\nend", "Check the remainder and increment only when it is zero."),
    ],
}

ALL_EXERCISES = [
    *[("dsa", p) for p in DSA_PROBLEMS],
    *[("sql", p) for p in SQL_PROBLEMS],
]
EXERCISE_IDS = {p["id"] for _, p in ALL_EXERCISES}


def get_csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def _is_safe_next_url(target: str | None) -> bool:
    if not target or not isinstance(target, str):
        return False
    if not target.startswith("/") or target.startswith("//") or "\\" in target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc


def _is_api_request() -> bool:
    return request.path.startswith("/api/")


def _is_loopback() -> bool:
    return request.remote_addr in {"127.0.0.1", "::1"}


def _build_reset_url(token: str) -> str:
    base = (os.environ.get("PRACTICE_LAB_BASE_URL") or "").strip().rstrip("/")
    if not base:
        port = int(os.environ.get("PRACTICE_LAB_PORT", "5001"))
        base = f"http://127.0.0.1:{port}"
    return f"{base}{url_for('reset_password', token=token)}"


@app.before_request
def enforce_auth_and_csrf():
    public_endpoints = {"login", "register", "forgot_password", "reset_password", "static"}
    get_csrf_token()

    if request.endpoint not in public_endpoints and session.get("user_id") is None:
        if _is_api_request():
            return jsonify({
                "ok": False,
                "phase": "auth",
                "output": "Your session expired. Log in again to use the local runner.",
            }), 401
        return redirect(url_for("login", next=request.path))

    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        expected = session.get("csrf_token", "")
        provided = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
        if not provided and request.is_json:
            body = request.get_json(silent=True) or {}
            if isinstance(body, dict):
                provided = body.get("csrf_token")
        if not expected or not isinstance(provided, str) or not secrets.compare_digest(expected, provided):
            if _is_api_request():
                return jsonify({
                    "ok": False,
                    "phase": "validation",
                    "output": "Invalid or missing security token. Reload the page and try again.",
                }), 403
            abort(400, description="Your form session expired or the security token was invalid. Go back, refresh the page, and try again.")
    return None


@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


@app.context_processor
def inject_template_globals():
    return {
        "current_username": session.get("username", "Student"),
        "csrf_token": get_csrf_token(),
        "asset_version": ASSET_VERSION,
        "public_demo": bool(app.config.get("PUBLIC_DEMO", False)),
    }


@contextmanager
def connect_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db():
    with connect_db() as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "progress" in tables and "user_id" not in {row[1] for row in db.execute("PRAGMA table_info(progress)")} and "progress_legacy" not in tables:
            db.execute("ALTER TABLE progress RENAME TO progress_legacy")
        if "learner_stats" in tables and "user_id" not in {row[1] for row in db.execute("PRAGMA table_info(learner_stats)")} and "learner_stats_legacy" not in tables:
            db.execute("ALTER TABLE learner_stats RENAME TO learner_stats_legacy")
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                reset_token_hash TEXT,
                reset_expires_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS employees (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                department TEXT NOT NULL,
                salary INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS progress (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                exercise_id TEXT NOT NULL,
                exercise_type TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                solved INTEGER NOT NULL DEFAULT 0,
                last_code TEXT,
                last_attempted_at TEXT,
                bookmarked INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, exercise_id)
            );
            CREATE TABLE IF NOT EXISTS learner_stats (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                credits INTEGER NOT NULL DEFAULT 0
            );
            """
        )
        progress_cols = {row[1] for row in db.execute("PRAGMA table_info(progress)")}
        if "last_code" not in progress_cols:
            db.execute("ALTER TABLE progress ADD COLUMN last_code TEXT")
        if "last_attempted_at" not in progress_cols:
            db.execute("ALTER TABLE progress ADD COLUMN last_attempted_at TEXT")
        if "bookmarked" not in progress_cols:
            db.execute("ALTER TABLE progress ADD COLUMN bookmarked INTEGER NOT NULL DEFAULT 0")

        count = db.execute("SELECT COUNT(*) FROM employees").fetchone()[0]
        if count == 0:
            db.executemany(
                "INSERT INTO employees (id, name, department, salary) VALUES (?, ?, ?, ?)",
                SEED_EMPLOYEES,
            )


def update_progress(user_id: int, exercise_id: str, exercise_type: str, solved: bool, last_code: str | None = None) -> bool:
    now = datetime.now(timezone.utc).isoformat()
    with connect_db() as db:
        existing = db.execute(
            "SELECT solved FROM progress WHERE user_id = ? AND exercise_id = ?",
            (user_id, exercise_id),
        ).fetchone()
        was_solved = bool(existing["solved"]) if existing else False
        db.execute(
            """INSERT INTO progress (user_id, exercise_id, exercise_type, attempts, solved, last_code, last_attempted_at)
               VALUES (?, ?, ?, 1, ?, ?, ?)
               ON CONFLICT(user_id, exercise_id) DO UPDATE SET
               attempts = attempts + 1,
               solved = MAX(solved, excluded.solved),
               last_code = COALESCE(excluded.last_code, progress.last_code),
               last_attempted_at = excluded.last_attempted_at""",
            (user_id, exercise_id, exercise_type, int(bool(solved)), last_code, now),
        )
    return bool(solved) and not was_solved


def get_exercise_progress(user_id: int, exercise_id: str) -> dict | None:
    with connect_db() as db:
        row = db.execute(
            "SELECT * FROM progress WHERE user_id = ? AND exercise_id = ?",
            (user_id, exercise_id),
        ).fetchone()
    return dict(row) if row else None


def clear_saved_code(user_id: int, exercise_id: str) -> None:
    with connect_db() as db:
        db.execute(
            "UPDATE progress SET last_code = NULL WHERE user_id = ? AND exercise_id = ?",
            (user_id, exercise_id),
        )


def toggle_bookmark(user_id: int, exercise_id: str, exercise_type: str) -> bool:
    with connect_db() as db:
        existing = db.execute(
            "SELECT bookmarked FROM progress WHERE user_id = ? AND exercise_id = ?",
            (user_id, exercise_id),
        ).fetchone()
        if existing:
            new_val = 0 if existing["bookmarked"] else 1
            db.execute(
                "UPDATE progress SET bookmarked = ? WHERE user_id = ? AND exercise_id = ?",
                (new_val, user_id, exercise_id),
            )
            return bool(new_val)
        db.execute(
            """INSERT INTO progress (user_id, exercise_id, exercise_type, attempts, solved, bookmarked)
               VALUES (?, ?, ?, 0, 0, 1)""",
            (user_id, exercise_id, exercise_type),
        )
        return True


def award_credits(user_id: int, points: int) -> None:
    if points <= 0:
        return
    with connect_db() as db:
        db.execute(
            "INSERT INTO learner_stats (user_id, credits) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET credits = credits + excluded.credits",
            (user_id, points),
        )


def run_python_submission(source: str, problem: dict) -> dict:
    function_name = problem["function"]
    return run_python_dsa(source, function_name, problem["tests"])


def run_sql_submission(query: str, problem: dict) -> dict:
    res = run_readonly_sql(query)
    if not res["ok"]:
        return {
            "ok": False,
            "phase": res["phase"],
            "message": res["output"],
            "columns": [],
            "rows": [],
            "expected_rows": problem["expected"],
            "expected_columns": problem.get("expected_columns", []),
        }
    actual = res["rows"]
    expected = problem["expected"]
    if actual != expected:
        if len(actual) != len(expected):
            detail = f"Returned {len(actual)} row(s), expected {len(expected)} row(s). Check your WHERE filter or GROUP BY."
        elif actual and expected and len(actual[0]) != len(expected[0]):
            detail = f"Returned {len(actual[0])} column(s), expected {len(expected[0])} column(s). Check your SELECT list."
        elif sorted(actual) == sorted(expected):
            detail = "The rows match, but the ordering is different. Check your ORDER BY clause."
        else:
            detail = "The values did not match the expected result. Compare the returned rows below with the prompt."
        return {
            "ok": False,
            "phase": "test_failure",
            "message": detail,
            "columns": res["columns"],
            "rows": actual,
            "expected_rows": expected,
            "expected_columns": problem.get("expected_columns", []),
        }
    return {
        "ok": True,
        "phase": "ok",
        "message": f"Correct! Your query returned all {len(actual)} expected row(s).",
        "columns": res["columns"],
        "rows": actual,
        "expected_rows": expected,
        "expected_columns": problem.get("expected_columns", []),
    }


def _send_password_reset(email: str, reset_url: str) -> bool:
    host = os.environ.get("PRACTICE_LAB_SMTP_HOST")
    sender = os.environ.get("PRACTICE_LAB_SMTP_FROM")
    if not host or not sender:
        return False
    port = int(os.environ.get("PRACTICE_LAB_SMTP_PORT", "587"))
    message = EmailMessage()
    message["Subject"] = "Reset your Practice Lab password"
    message["From"] = sender
    message["To"] = email
    message.set_content(f"Use this link within 30 minutes to reset your password:\n\n{reset_url}\n")
    with smtplib.SMTP(host, port, timeout=15) as mail:
        if os.environ.get("PRACTICE_LAB_SMTP_STARTTLS", "1") != "0":
            mail.starttls()
        username = os.environ.get("PRACTICE_LAB_SMTP_USER")
        password = os.environ.get("PRACTICE_LAB_SMTP_PASSWORD")
        if username and password:
            mail.login(username, password)
        mail.send_message(message)
    return True


def _enriched_language_tracks() -> list[dict]:
    runtime_map = {item["id"]: item for item in available_runtimes()}
    tracks = []
    for track in LANGUAGE_TRACKS:
        rt = runtime_map.get(track["slug"], {})
        is_installed = bool(rt.get("available"))
        if track["slug"] == "python":
            status = "Graded DSA + Studio"
        elif is_installed:
            status = "Prompts + Studio ready"
        else:
            status = "Prompts & solutions"
        tracks.append({
            **track,
            "status": status,
            "runtime_available": is_installed,
            "runtime_note": rt.get("note", "Runtime not detected locally."),
        })
    return tracks


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id") is not None:
        return redirect(url_for("index"))
    form_username = ""
    form_email = ""
    if request.method == "POST":
        form_username = request.form.get("username", "").strip()
        form_email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", form_username):
            flash("Choose a login ID with 3–32 letters, numbers, dots, dashes, or underscores.", "error")
        elif not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", form_email):
            flash("Enter a valid email address for password recovery.", "error")
        elif len(password) < 8:
            flash("Use a password with at least 8 characters.", "error")
        else:
            with connect_db() as db:
                is_first_user = db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
                try:
                    db.execute(
                        "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                        (form_username, form_email, generate_password_hash(password)),
                    )
                except sqlite3.IntegrityError:
                    flash("That login ID or email is already registered.", "error")
                else:
                    user_id = db.execute("SELECT id FROM users WHERE username = ?", (form_username,)).fetchone()[0]
                    db.execute("INSERT INTO learner_stats (user_id, credits) VALUES (?, 0)", (user_id,))
                    if is_first_user:
                        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                        if "progress_legacy" in tables:
                            db.execute(
                                "INSERT OR IGNORE INTO progress (user_id, exercise_id, exercise_type, attempts, solved) "
                                "SELECT ?, exercise_id, exercise_type, attempts, solved FROM progress_legacy",
                                (user_id,),
                            )
                        if "learner_stats_legacy" in tables:
                            legacy = db.execute("SELECT credits FROM learner_stats_legacy WHERE id = 1").fetchone()
                            if legacy:
                                db.execute("UPDATE learner_stats SET credits = ? WHERE user_id = ?", (legacy[0], user_id))
                    session.clear()
                    session["user_id"] = user_id
                    session["username"] = form_username
                    session["csrf_token"] = secrets.token_urlsafe(32)
                    flash("Your student account is ready. Your progress is saved privately to this account.", "success")
                    return redirect(url_for("index"))
    return render_template("auth.html", page="register", form_username=form_username, form_email=form_email)


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id") is not None:
        return redirect(url_for("index"))
    next_url = request.args.get("next") or request.form.get("next") or ""
    form_login_id = ""
    if request.method == "POST":
        form_login_id = request.form.get("login_id", "").strip()
        password = request.form.get("password", "")
        with connect_db() as db:
            user = db.execute("SELECT * FROM users WHERE username = ? OR email = ?", (form_login_id, form_login_id)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["csrf_token"] = secrets.token_urlsafe(32)
            if _is_safe_next_url(next_url):
                return redirect(next_url)
            return redirect(url_for("index"))
        flash("Login ID/email or password is incorrect.", "error")
    return render_template("auth.html", page="login", form_login_id=form_login_id, next_url=next_url if _is_safe_next_url(next_url) else "")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        with connect_db() as db:
            user = db.execute("SELECT id, email FROM users WHERE email = ?", (email,)).fetchone()
            if user:
                token = secrets.token_urlsafe(32)
                token_hash = hashlib.sha256(token.encode()).hexdigest()
                expires = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
                db.execute(
                    "UPDATE users SET reset_token_hash = ?, reset_expires_at = ? WHERE id = ?",
                    (token_hash, expires, user["id"]),
                )
                reset_url = _build_reset_url(token)
                try:
                    _send_password_reset(user["email"], reset_url)
                except (OSError, smtplib.SMTPException, ValueError):
                    app.logger.exception("Password reset email could not be delivered")
        flash(
            "If that email belongs to an account, password reset instructions have been sent. "
            "If email delivery is not configured, ask the app owner to set it up.",
            "success",
        )
        return redirect(url_for("forgot_password"))
    return render_template("auth.html", page="forgot")


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with connect_db() as db:
        user = db.execute(
            "SELECT id FROM users WHERE reset_token_hash = ? AND reset_expires_at > ?",
            (token_hash, datetime.now(timezone.utc).isoformat()),
        ).fetchone()
    if not user:
        flash("That password reset link is invalid or expired. Request a new one.", "error")
        return redirect(url_for("forgot_password"))
    if request.method == "POST":
        password = request.form.get("password", "")
        if len(password) < 8:
            flash("Use a password with at least 8 characters.", "error")
        else:
            with connect_db() as db:
                db.execute(
                    "UPDATE users SET password_hash = ?, reset_token_hash = NULL, reset_expires_at = NULL WHERE id = ?",
                    (generate_password_hash(password), user["id"]),
                )
            flash("Password updated. Please log in with your new password.", "success")
            return redirect(url_for("login"))
    return render_template("auth.html", page="reset")


@app.route("/")
def index():
    user_id = session["user_id"]
    with connect_db() as db:
        rows = db.execute("SELECT * FROM progress WHERE user_id = ?", (user_id,)).fetchall()
        stats_row = db.execute("SELECT credits FROM learner_stats WHERE user_id = ?", (user_id,)).fetchone()
    progress = {row["exercise_id"]: dict(row) for row in rows}
    exercise_rows = [row for row in rows if row["exercise_id"] in EXERCISE_IDS]
    solved_count = sum(1 for row in exercise_rows if row["solved"])
    attempted_count = sum(1 for row in exercise_rows if row["attempts"] > 0)
    total_attempts = sum(row["attempts"] for row in exercise_rows)
    bookmarked_count = sum(1 for row in exercise_rows if row["bookmarked"])
    credit_score = stats_row["credits"] if stats_row else 0
    total = len(DSA_PROBLEMS) + len(SQL_PROBLEMS)

    query_text = request.args.get("q", "").strip()
    difficulty_filter = request.args.get("difficulty", "").strip()
    status_filter = request.args.get("status", "").strip()
    topic_filter = request.args.get("topic", "").strip()

    def matches_filters(problem: dict) -> bool:
        item = progress.get(problem["id"])
        if query_text:
            haystack = f"{problem['title']} {problem.get('topic', '')} {problem['prompt']}".lower()
            if query_text.lower() not in haystack:
                return False
        if difficulty_filter and problem["difficulty"].lower() != difficulty_filter.lower():
            return False
        if topic_filter and problem.get("topic", "").lower() != topic_filter.lower():
            return False
        if status_filter == "solved" and not (item and item["solved"]):
            return False
        if status_filter == "unsolved" and (item and item["solved"]):
            return False
        if status_filter == "attempted" and not (item and item["attempts"] > 0 and not item["solved"]):
            return False
        if status_filter == "bookmarked" and not (item and item["bookmarked"]):
            return False
        return True

    filtered_dsa = [p for p in DSA_PROBLEMS if matches_filters(p)]
    filtered_sql = [p for p in SQL_PROBLEMS if matches_filters(p)]
    all_topics = sorted({p["topic"] for _, p in ALL_EXERCISES if p.get("topic")})

    in_progress = []
    for kind, p in ALL_EXERCISES:
        item = progress.get(p["id"])
        if item and item["attempts"] > 0 and not item["solved"]:
            in_progress.append((item.get("last_attempted_at") or "", kind, p))
    in_progress.sort(key=lambda entry: entry[0], reverse=True)

    next_challenge = None
    if in_progress:
        _, kind, p = in_progress[0]
        next_challenge = {"kind": kind, "problem": p, "label": f"Continue: {p['title']}", "url": url_for(kind, problem_id=p["id"])}
    else:
        unsolved = [(kind, p) for kind, p in ALL_EXERCISES if not (progress.get(p["id"]) and progress[p["id"]]["solved"])]
        easy_unsolved = [(kind, p) for kind, p in unsolved if p["difficulty"] == "Easy"]
        pick = easy_unsolved[0] if easy_unsolved else (unsolved[0] if unsolved else None)
        if pick:
            kind, p = pick
            action_word = "Start" if total_attempts == 0 else "Next up"
            next_challenge = {"kind": kind, "problem": p, "label": f"{action_word}: {p['title']}", "url": url_for(kind, problem_id=p["id"])}

    recent_exercises = []
    for kind, p in ALL_EXERCISES:
        item = progress.get(p["id"])
        if item and item.get("last_attempted_at"):
            recent_exercises.append({
                "kind": kind,
                "kind_label": "Python DSA" if kind == "dsa" else "SQL",
                "problem": p,
                "item": item,
                "url": url_for(kind, problem_id=p["id"]),
                "ts": item["last_attempted_at"],
            })
    recent_exercises.sort(key=lambda entry: entry["ts"], reverse=True)
    recent_exercises = recent_exercises[:4]

    tracks = _enriched_language_tracks()
    installed_runtime_count = sum(1 for item in available_runtimes() if item["available"])

    return render_template(
        "index.html",
        dsa=filtered_dsa,
        sql=filtered_sql,
        dsa_total=len(DSA_PROBLEMS),
        sql_total=len(SQL_PROBLEMS),
        languages=tracks,
        installed_runtime_count=installed_runtime_count,
        progress=progress,
        solved_count=solved_count,
        attempted_count=attempted_count,
        total_attempts=total_attempts,
        bookmarked_count=bookmarked_count,
        credit_score=credit_score,
        total=total,
        next_challenge=next_challenge,
        recent_exercises=recent_exercises,
        all_topics=all_topics,
        filters={
            "q": query_text,
            "difficulty": difficulty_filter,
            "status": status_filter,
            "topic": topic_filter,
        },
        has_active_filters=bool(query_text or difficulty_filter or status_filter or topic_filter),
    )


@app.route("/studio")
def studio():
    runtimes = available_runtimes()
    requested_lang = request.args.get("lang", "python").strip().lower()
    valid_ids = {item["id"] for item in runtimes}
    initial_lang = requested_lang if requested_lang in valid_ids else "python"
    return render_template(
        "studio.html",
        languages=runtimes,
        initial_lang=initial_lang,
        project_dir=str(BASE_DIR),
        seed_employees=SEED_EMPLOYEES,
    )


@app.route("/api/run", methods=["POST"])
def run_code():
    if not _is_loopback():
        abort(403)
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "phase": "validation", "output": "Send a JSON request body."}), 400
    language = str(payload.get("language", "python")).strip().lower()
    if app.config.get("PUBLIC_DEMO") and language != "sql":
        return jsonify({"ok": False, "phase": "unavailable", "output": "Code execution is disabled in this public demo."}), 403
    result = execute(language, payload.get("source", ""), payload.get("stdin", ""))
    credits_awarded = 0
    if result.get("ok"):
        newly_tried = update_progress(session["user_id"], f"studio:{language}", "studio", True)
        if newly_tried:
            credits_awarded = 2
            award_credits(session["user_id"], credits_awarded)
    result["credits_awarded"] = credits_awarded
    return jsonify(result)


@app.route("/api/terminal", methods=["POST"])
def run_terminal_command():
    if not _is_loopback():
        abort(403)
    if app.config.get("PUBLIC_DEMO"):
        return jsonify({"ok": False, "phase": "unavailable", "output": "The terminal is disabled in this public demo."}), 403
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "phase": "validation", "output": "Send a JSON request body."}), 400
    result = execute_terminal_command(payload.get("command", ""), payload.get("cwd") or BASE_DIR)
    result["credits_awarded"] = 0
    return jsonify(result)


@app.route("/language/<slug>")
def language_practice(slug):
    if slug == "sql":
        return redirect(url_for("sql", problem_id=SQL_PROBLEMS[0]["id"]))
    tracks = _enriched_language_tracks()
    track = next((item for item in tracks if item["slug"] == slug), None)
    if track is None:
        abort(404)
    challenge = LANGUAGE_CHALLENGES.get(slug)
    if challenge is None:
        abort(404)
    questions = [
        {"title": title, "prompt": prompt, "solution": solution, "hint": tip}
        for title, prompt, solution, tip in LANGUAGE_ANSWER_SETS.get(slug, [])
    ]
    return render_template("language.html", track=track, challenge=challenge, questions=questions)


def _neighbors(problem_list: list[dict], problem_id: str):
    idx = next((i for i, item in enumerate(problem_list) if item["id"] == problem_id), None)
    if idx is None:
        return None, None
    prev_p = problem_list[idx - 1] if idx > 0 else None
    next_p = problem_list[idx + 1] if idx + 1 < len(problem_list) else None
    return prev_p, next_p


@app.route("/dsa/<problem_id>", methods=["GET", "POST"])
def dsa(problem_id):
    problem = next((item for item in DSA_PROBLEMS if item["id"] == problem_id), None)
    if problem is None:
        abort(404)
    user_id = session["user_id"]
    item_progress = get_exercise_progress(user_id, problem_id)
    result = None
    code = (item_progress.get("last_code") if item_progress and item_progress.get("last_code") is not None else problem["starter"])

    if request.method == "POST":
        action = request.form.get("action", "run")
        if action == "reset":
            clear_saved_code(user_id, problem_id)
            flash("Editor reset to starter code.", "hint")
            return redirect(url_for("dsa", problem_id=problem_id))
        if app.config.get("PUBLIC_DEMO"):
            flash("Python execution is disabled in this public demo. You can still read the exercise and reference solution.", "error")
            return redirect(url_for("dsa", problem_id=problem_id))
        code = request.form.get("code", "")
        eval_result = run_python_submission(code, problem)
        solved = bool(eval_result["ok"])
        newly_solved = update_progress(user_id, problem_id, "dsa", solved, last_code=code)
        credits_awarded = 10 if newly_solved else 0
        award_credits(user_id, credits_awarded)
        item_progress = get_exercise_progress(user_id, problem_id)
        result = {
            "solved": solved,
            "already_solved": solved and not newly_solved,
            "phase": eval_result["phase"],
            "message": eval_result["message"],
            "stdout": eval_result.get("stdout", ""),
            "test_results": eval_result.get("test_results", []),
            "credits_awarded": credits_awarded,
        }

    prev_p, next_p = _neighbors(DSA_PROBLEMS, problem_id)
    return render_template(
        "exercise.html",
        problem=problem,
        kind="Python DSA",
        exercise_type="dsa",
        code=code,
        result=result,
        item_progress=item_progress,
        prev_problem=prev_p,
        next_problem=next_p,
        seed_employees=None,
    )


@app.route("/sql/<problem_id>", methods=["GET", "POST"])
def sql(problem_id):
    problem = next((item for item in SQL_PROBLEMS if item["id"] == problem_id), None)
    if problem is None:
        abort(404)
    user_id = session["user_id"]
    item_progress = get_exercise_progress(user_id, problem_id)
    result = None
    code = (item_progress.get("last_code") if item_progress and item_progress.get("last_code") is not None else problem["starter"])

    if request.method == "POST":
        action = request.form.get("action", "run")
        if action == "reset":
            clear_saved_code(user_id, problem_id)
            flash("Editor reset to starter query.", "hint")
            return redirect(url_for("sql", problem_id=problem_id))
        code = request.form.get("code", "")
        eval_result = run_sql_submission(code, problem)
        solved = bool(eval_result["ok"])
        newly_solved = update_progress(user_id, problem_id, "sql", solved, last_code=code)
        credits_awarded = 10 if newly_solved else 0
        award_credits(user_id, credits_awarded)
        item_progress = get_exercise_progress(user_id, problem_id)
        result = {
            "solved": solved,
            "already_solved": solved and not newly_solved,
            "phase": eval_result["phase"],
            "message": eval_result["message"],
            "columns": eval_result.get("columns", []),
            "rows": eval_result.get("rows", []),
            "expected_rows": eval_result.get("expected_rows", []),
            "expected_columns": eval_result.get("expected_columns", []),
            "credits_awarded": credits_awarded,
        }

    prev_p, next_p = _neighbors(SQL_PROBLEMS, problem_id)
    return render_template(
        "exercise.html",
        problem=problem,
        kind="SQL",
        exercise_type="sql",
        code=code,
        result=result,
        item_progress=item_progress,
        prev_problem=prev_p,
        next_problem=next_p,
        seed_employees=SEED_EMPLOYEES,
    )


@app.route("/bookmark/<exercise_type>/<problem_id>", methods=["POST"])
def bookmark_exercise(exercise_type, problem_id):
    if exercise_type not in {"dsa", "sql"} or problem_id not in EXERCISE_IDS:
        abort(404)
    bookmarked = toggle_bookmark(session["user_id"], problem_id, exercise_type)
    if request.headers.get("Accept", "").startswith("application/json") or request.is_json:
        return jsonify({"ok": True, "bookmarked": bookmarked})
    flash("Saved to your bookmarks." if bookmarked else "Removed from bookmarks.", "hint")
    return redirect(url_for(exercise_type, problem_id=problem_id))


@app.route("/hint/<problem_id>")
def hint(problem_id):
    dsa_problem = next((item for item in DSA_PROBLEMS if item["id"] == problem_id), None)
    if dsa_problem is not None:
        flash(dsa_problem["hint"], "hint")
        return redirect(url_for("dsa", problem_id=problem_id))
    sql_problem = next((item for item in SQL_PROBLEMS if item["id"] == problem_id), None)
    if sql_problem is not None:
        flash(sql_problem["hint"], "hint")
        return redirect(url_for("sql", problem_id=problem_id))
    abort(404)


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(413)
def handle_http_error(error):
    code = getattr(error, "code", 500)
    if _is_api_request():
        return jsonify({"ok": False, "phase": "validation", "output": error.description or "Request error."}), code
    titles = {
        400: "Request could not be processed",
        403: "Access restricted",
        404: "Page not found",
        413: "Submission is too large",
    }
    return render_template(
        "error.html",
        code=code,
        title=titles.get(code, "Something went wrong"),
        message=error.description or "Please return to the dashboard and try again.",
    ), code


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PRACTICE_LAB_PORT", "5001"))
    print(f"Practice Lab source: {Path(__file__).resolve()}")
    print(f"Language tracks: {len(LANGUAGE_TRACKS)}")
    print(f"Open http://127.0.0.1:{port}/ in your regular browser")
    app.run(host="127.0.0.1", port=port, debug=False)
