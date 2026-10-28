"""A small Python and SQL practice app for local learning."""

from __future__ import annotations

import io
import json
import hashlib
import os
import re
import secrets
import smtplib
import sqlite3
import sys
import traceback
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from runner import available_runtimes, execute, execute_terminal_command

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "practice.db"
app = Flask(__name__)
app.secret_key = os.environ.get("PRACTICE_LAB_SECRET") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")


@app.before_request
def require_student_login():
    if request.endpoint in {"login", "register", "forgot_password", "reset_password", "static"}:
        return None
    if session.get("user_id") is None:
        return redirect(url_for("login", next=request.path))
    return None


@app.context_processor
def inject_student_name():
    return {"current_username": session.get("username", "Student")}

DSA_PROBLEMS = [
    {
        "id": "two-sum",
        "title": "Two Sum",
        "difficulty": "Easy",
        "topic": "Arrays and hash maps",
        "prompt": "Return the indices of two values in nums that add up to target. Assume exactly one solution and do not reuse an element.",
        "starter": "def two_sum(nums, target):\n    # Return a pair of indices\n    pass\n",
        "tests": [("two_sum([2, 7, 11, 15], 9)", [0, 1]), ("two_sum([3, 2, 4], 6)", [1, 2])],
        "hint": "Store each number's index in a dictionary. For each number, look for target minus that number.",
    },
    {
        "id": "valid-palindrome",
        "title": "Valid Palindrome",
        "difficulty": "Easy",
        "topic": "Strings and two pointers",
        "prompt": "Return True when text reads the same forwards and backwards after ignoring spaces, punctuation, and letter case.",
        "starter": "def is_palindrome(text):\n    # Return a boolean\n    pass\n",
        "tests": [("is_palindrome('A man, a plan, a canal: Panama')", True), ("is_palindrome('hello')", False)],
        "hint": "Normalize to lowercase alphanumeric characters, then compare with the reversed string or use two pointers.",
    },
    {
        "id": "binary-search",
        "title": "Binary Search",
        "difficulty": "Easy",
        "topic": "Searching",
        "prompt": "Given a sorted list nums and a target, return its index or -1 if it is not present. Aim for O(log n).",
        "starter": "def binary_search(nums, target):\n    # Return an index or -1\n    pass\n",
        "tests": [("binary_search([-3, 0, 4, 9, 12], 9)", 3), ("binary_search([1, 2, 5], 3)", -1)],
        "hint": "Keep left and right bounds. Check the middle element and discard half the remaining range each iteration.",
    },
    {
        "id": "reverse-string",
        "title": "Reverse a String",
        "difficulty": "Easy",
        "topic": "Strings",
        "function": "reverse_string",
        "prompt": "Return a new string with the characters in reverse order.",
        "starter": "def reverse_string(text):\n    # Return the reversed text\n    pass\n",
        "tests": [("reverse_string('hello')", "olleh"), ("reverse_string('')", "")],
        "hint": "Use slicing with a step of -1, or build the result from the end to the beginning.",
    },
    {
        "id": "contains-duplicate",
        "title": "Contains Duplicate",
        "difficulty": "Easy",
        "topic": "Arrays and sets",
        "function": "contains_duplicate",
        "prompt": "Return True if any value appears more than once in the list.",
        "starter": "def contains_duplicate(numbers):\n    # Return True when a value repeats\n    pass\n",
        "tests": [("contains_duplicate([1, 2, 3, 1])", True), ("contains_duplicate([1, 2, 3])", False)],
        "hint": "Compare the list length with the number of unique values in a set.",
    },
    {
        "id": "max-subarray",
        "title": "Maximum Subarray",
        "difficulty": "Medium",
        "topic": "Arrays and dynamic programming",
        "function": "max_subarray",
        "prompt": "Return the largest sum from any non-empty contiguous part of the list.",
        "starter": "def max_subarray(numbers):\n    # Return the largest contiguous sum\n    pass\n",
        "tests": [("max_subarray([-2, 1, -3, 4, -1, 2, 1, -5, 4])", 6), ("max_subarray([-3, -1, -2])", -1)],
        "hint": "Keep the best sum ending at the current position and the best sum seen overall.",
    },
    {
        "id": "first-unique-character",
        "title": "First Unique Character",
        "difficulty": "Easy",
        "topic": "Strings and hash maps",
        "function": "first_unique_character",
        "prompt": "Return the first character that occurs once, or an empty string if there is none.",
        "starter": "def first_unique_character(text):\n    # Return the first non-repeating character\n    pass\n",
        "tests": [("first_unique_character('leetcode')", "l"), ("first_unique_character('aabb')", "")],
        "hint": "Count each character, then scan the text from left to right for a count of one.",
    },
]

SQL_PROBLEMS = [
    {
        "id": "engineering-salaries",
        "title": "Engineering Salaries",
        "difficulty": "Easy",
        "prompt": "Return the names and salaries of employees in the Engineering department, ordered by salary from highest to lowest.",
        "starter": "SELECT name, salary\nFROM employees\n-- Add your filter and ordering\n",
        "expected": [("Asha", 120000), ("Mina", 105000), ("Ravi", 95000)],
        "hint": "Filter with WHERE department = 'Engineering', then sort with ORDER BY salary DESC.",
    },
    {
        "id": "department-counts",
        "title": "Employee Count by Department",
        "difficulty": "Easy",
        "prompt": "Return each department and its employee count, ordered by department name.",
        "starter": "SELECT department, COUNT(*) AS employee_count\nFROM employees\n-- Group and order the results\n",
        "expected": [("Engineering", 3), ("Marketing", 2), ("Sales", 2)],
        "hint": "Use GROUP BY department and ORDER BY department.",
    },
    {
        "id": "highest-salaries",
        "title": "High Earners",
        "difficulty": "Easy",
        "prompt": "Return employee names and salaries of people earning at least 95000, from highest to lowest salary.",
        "starter": "SELECT name, salary\nFROM employees\n-- Add the salary filter and sort\n",
        "expected": [("Asha", 120000), ("Mina", 105000), ("Zara", 97000), ("Ravi", 95000)],
        "hint": "Filter with WHERE salary >= 95000, then use ORDER BY salary DESC.",
    },
    {
        "id": "sales-team",
        "title": "Sales Team",
        "difficulty": "Easy",
        "prompt": "Return the names of employees in Sales, ordered alphabetically.",
        "starter": "SELECT name\nFROM employees\n-- Filter to Sales and sort by name\n",
        "expected": [("Leo",), ("Zara",)],
        "hint": "Use WHERE department = 'Sales' and ORDER BY name.",
    },
    {
        "id": "department-payroll",
        "title": "Department Payroll",
        "difficulty": "Medium",
        "prompt": "Return each department and its total salary cost, ordered by department name.",
        "starter": "SELECT department, SUM(salary) AS payroll\nFROM employees\n-- Group and order the results\n",
        "expected": [("Engineering", 320000), ("Marketing", 179000), ("Sales", 179000)],
        "hint": "Group by department and calculate SUM(salary).",
    },
]

# Language tracks that have practice prompts ready. Python and SQL use the
# runnable exercise routes; the remaining tracks provide learning prompts,
# starter code and hints until an isolated runtime is added for each language.
LANGUAGE_TRACKS = [
    {"slug": "python", "name": "Python", "group": "Popular", "status": "Runnable practice", "tone": "python"},
    {"slug": "javascript", "name": "JavaScript", "group": "Popular", "status": "Prompts & hints", "tone": "js"},
    {"slug": "java", "name": "Java", "group": "Popular", "status": "Prompts & hints", "tone": "java"},
    {"slug": "cpp", "name": "C++", "group": "Popular", "status": "Prompts & hints", "tone": "cpp"},
    {"slug": "c", "name": "C", "group": "Popular", "status": "Prompts & hints", "tone": "c"},
    {"slug": "csharp", "name": "C#", "group": "Popular", "status": "Prompts & hints", "tone": "csharp"},
    {"slug": "typescript", "name": "TypeScript", "group": "Popular", "status": "Prompts & hints", "tone": "ts"},
    {"slug": "go", "name": "Go", "group": "Popular", "status": "Prompts & hints", "tone": "go"},
    {"slug": "rust", "name": "Rust", "group": "Popular", "status": "Prompts & hints", "tone": "rust"},
    {"slug": "php", "name": "PHP", "group": "Web", "status": "Prompts & hints", "tone": "php"},
    {"slug": "ruby", "name": "Ruby", "group": "Web", "status": "Prompts & hints", "tone": "ruby"},
    {"slug": "swift", "name": "Swift", "group": "Mobile", "status": "Prompts & hints", "tone": "swift"},
    {"slug": "kotlin", "name": "Kotlin", "group": "Mobile", "status": "Prompts & hints", "tone": "kotlin"},
    {"slug": "dart", "name": "Dart", "group": "Mobile", "status": "Prompts & hints", "tone": "dart"},
    {"slug": "r", "name": "R", "group": "Data", "status": "Prompts & hints", "tone": "r"},
    {"slug": "matlab", "name": "MATLAB", "group": "Data", "status": "Prompts & hints", "tone": "matlab"},
    {"slug": "scala", "name": "Scala", "group": "Data", "status": "Prompts & hints", "tone": "scala"},
    {"slug": "perl", "name": "Perl", "group": "Other", "status": "Prompts & hints", "tone": "perl"},
    {"slug": "lua", "name": "Lua", "group": "Other", "status": "Prompts & hints", "tone": "lua"},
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
    "swift": {"title": "Array Total", "prompt": "Write a function that receives an array of Int and returns their sum.", "starter": "func arrayTotal(_ numbers: [Int]) -> Int {\n    // return the sum\n    return 0\n}\n", "hint": "Use reduce(into: 0) or loop over each Int."},
    "kotlin": {"title": "Array Total", "prompt": "Write a function that receives a list of Int and returns their sum.", "starter": "fun arrayTotal(numbers: List<Int>): Int {\n    // return the sum\n    return 0\n}\n", "hint": "Kotlin collections provide sum(), or you can use a loop."},
    "dart": {"title": "Array Total", "prompt": "Write a function that receives a list of integers and returns their sum.", "starter": "int arrayTotal(List<int> numbers) {\n  // return the sum\n  return 0;\n}\n", "hint": "Loop over the list and add each value to an int accumulator."},
    "r": {"title": "Vector Total", "prompt": "Write an R function that receives a numeric vector and returns its sum.", "starter": "array_total <- function(numbers) {\n  # return the sum\n}\n", "hint": "R has a built-in sum() function that handles numeric vectors."},
    "matlab": {"title": "Vector Total", "prompt": "Write a MATLAB function that receives a vector and returns its sum.", "starter": "function total = arrayTotal(numbers)\n    % return the sum\nend\n", "hint": "Use MATLAB's sum function for a vector."},
    "scala": {"title": "Array Total", "prompt": "Write a Scala method that receives a sequence of Int and returns their sum.", "starter": "def arrayTotal(numbers: Seq[Int]): Int = {\n  // return the sum\n  0\n}\n", "hint": "Seq has a sum method; foldLeft is another useful option."},
    "perl": {"title": "Array Total", "prompt": "Write a Perl subroutine that receives a list of numbers and returns their sum.", "starter": "sub array_total {\n    my @numbers = @_;\n    # return the sum\n}\n", "hint": "Loop through @numbers and accumulate into a scalar variable."},
    "lua": {"title": "Array Total", "prompt": "Write a Lua function that receives a table of numbers and returns their sum.", "starter": "function array_total(numbers)\n    -- return the sum\nend\n", "hint": "Use ipairs(numbers) to visit each array value."},
}

# Each language gets three short problems with an answer and a learning tip.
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

SEED_EMPLOYEES = [
    ("Asha", "Engineering", 120000),
    ("Mina", "Engineering", 105000),
    ("Ravi", "Engineering", 95000),
    ("Noah", "Marketing", 88000),
    ("Ivy", "Marketing", 91000),
    ("Leo", "Sales", 82000),
    ("Zara", "Sales", 97000),
]


@contextmanager
def connect_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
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
                PRIMARY KEY (user_id, exercise_id)
            );
            CREATE TABLE IF NOT EXISTS learner_stats (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                credits INTEGER NOT NULL DEFAULT 0
            );
            """
        )
        count = db.execute("SELECT COUNT(*) FROM employees").fetchone()[0]
        if count == 0:
            db.executemany(
                "INSERT INTO employees (name, department, salary) VALUES (?, ?, ?)",
                SEED_EMPLOYEES,
            )


def update_progress(user_id, exercise_id, exercise_type, solved):
    with connect_db() as db:
        db.execute(
            """INSERT INTO progress (user_id, exercise_id, exercise_type, attempts, solved)
               VALUES (?, ?, ?, 1, ?)
               ON CONFLICT(user_id, exercise_id) DO UPDATE SET
               attempts = attempts + 1, solved = MAX(solved, excluded.solved)""",
            (user_id, exercise_id, exercise_type, int(solved)),
        )


def award_credits(user_id, points):
    if points <= 0:
        return
    with connect_db() as db:
        db.execute("INSERT INTO learner_stats (user_id, credits) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET credits = credits + excluded.credits", (user_id, points))


def python_namespace():
    # This is a learning demo, not a hardened sandbox. Never expose it to untrusted users.
    safe_builtins = {
        "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict,
        "enumerate": enumerate, "float": float, "int": int, "len": len,
        "list": list, "max": max, "min": min, "range": range, "reversed": reversed,
        "set": set, "sorted": sorted, "str": str, "sum": sum, "tuple": tuple,
        "zip": zip, "ValueError": ValueError, "print": print,
    }
    return {"__builtins__": safe_builtins}


def run_python_submission(source, problem):
    namespace = python_namespace()
    output = io.StringIO()
    try:
        with redirect_stdout(output):
            exec(compile(source, "<submission>", "exec"), namespace, namespace)
            function_name = problem.get("function") or ("two_sum" if problem["id"] == "two-sum" else (
                "is_palindrome" if problem["id"] == "valid-palindrome" else "binary_search"
            ))
            function = namespace.get(function_name)
            if not callable(function):
                return False, f"Define the required function: {function_name}."
            for expression, expected in problem["tests"]:
                actual = eval(expression, namespace, {function_name: function})
                if actual != expected:
                    return False, f"A test failed. Expected {expected!r}, got {actual!r}."
        return True, "All sample tests passed."
    except Exception as exc:  # Show a concise error while keeping the app usable.
        return False, f"{type(exc).__name__}: {exc}"


def run_sql_submission(query, problem):
    normalized = query.strip().lower()
    if not normalized.startswith("select") or ";" in normalized.rstrip(";"):
        return False, "For this practice app, submit one SELECT statement only."
    try:
        with connect_db() as db:
            rows = db.execute(query).fetchall()
        actual = [tuple(row) for row in rows]
        if actual != problem["expected"]:
            return False, f"Results did not match. Returned {len(actual)} row(s); check columns, filters, and ordering."
        return True, "Correct. Your result matches the expected rows."
    except sqlite3.Error as exc:
        return False, f"SQL error: {exc}"


def _send_password_reset(email, reset_url):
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


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id") is not None:
        return redirect(url_for("index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
            flash("Choose a login ID with 3–32 letters, numbers, dots, dashes, or underscores.", "error")
        elif not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            flash("Enter a valid email address for password recovery.", "error")
        elif len(password) < 8:
            flash("Use a password with at least 8 characters.", "error")
        else:
            with connect_db() as db:
                is_first_user = db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
                try:
                    db.execute("INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                               (username, email, generate_password_hash(password)))
                except sqlite3.IntegrityError:
                    flash("That login ID or email is already registered.", "error")
                else:
                    user_id = db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()[0]
                    db.execute("INSERT INTO learner_stats (user_id, credits) VALUES (?, 0)", (user_id,))
                    if is_first_user:
                        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                        if "progress_legacy" in tables:
                            db.execute("INSERT OR IGNORE INTO progress (user_id, exercise_id, exercise_type, attempts, solved) SELECT ?, exercise_id, exercise_type, attempts, solved FROM progress_legacy", (user_id,))
                        if "learner_stats_legacy" in tables:
                            legacy = db.execute("SELECT credits FROM learner_stats_legacy WHERE id = 1").fetchone()
                            if legacy:
                                db.execute("UPDATE learner_stats SET credits = ? WHERE user_id = ?", (legacy[0], user_id))
                    session.clear()
                    session["user_id"] = user_id
                    session["username"] = username
                    flash("Your student account is ready. Your progress is private to this account.", "success")
                    return redirect(url_for("index"))
    return render_template("auth.html", page="register")


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id") is not None:
        return redirect(url_for("index"))
    if request.method == "POST":
        login_id = request.form.get("login_id", "").strip()
        password = request.form.get("password", "")
        with connect_db() as db:
            user = db.execute("SELECT * FROM users WHERE username = ? OR email = ?", (login_id, login_id)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            return redirect(url_for("index"))
        flash("Login ID/email or password is incorrect.", "error")
    return render_template("auth.html", page="login")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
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
                db.execute("UPDATE users SET reset_token_hash = ?, reset_expires_at = ? WHERE id = ?",
                           (token_hash, expires, user["id"]))
                reset_url = url_for("reset_password", token=token, _external=True)
                try:
                    _send_password_reset(user["email"], reset_url)
                except (OSError, smtplib.SMTPException, ValueError):
                    app.logger.exception("Password reset email could not be delivered")
        flash("If that email belongs to an account, password reset instructions have been sent. If email delivery is not configured, ask the app owner to set it up.", "success")
        return redirect(url_for("forgot_password"))
    return render_template("auth.html", page="forgot")


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with connect_db() as db:
        user = db.execute("SELECT id FROM users WHERE reset_token_hash = ? AND reset_expires_at > ?",
                          (token_hash, datetime.now(timezone.utc).isoformat())).fetchone()
    if not user:
        flash("That password reset link is invalid or expired. Request a new one.", "error")
        return redirect(url_for("forgot_password"))
    if request.method == "POST":
        password = request.form.get("password", "")
        if len(password) < 8:
            flash("Use a password with at least 8 characters.", "error")
        else:
            with connect_db() as db:
                db.execute("UPDATE users SET password_hash = ?, reset_token_hash = NULL, reset_expires_at = NULL WHERE id = ?",
                           (generate_password_hash(password), user["id"]))
            flash("Password updated. Please log in with your new password.", "success")
            return redirect(url_for("login"))
    return render_template("auth.html", page="reset")


@app.route("/")
def index():
    user_id = session["user_id"]
    with connect_db() as db:
        rows = db.execute("SELECT * FROM progress WHERE user_id = ?", (user_id,)).fetchall()
    progress = {row["exercise_id"]: dict(row) for row in rows}
    solved_count = sum(row["solved"] for row in rows)
    attempts = sum(row["attempts"] for row in rows)
    with connect_db() as db:
        credit_score = db.execute("SELECT credits FROM learner_stats WHERE user_id = ?", (user_id,)).fetchone()[0]
    return render_template("index.html", dsa=DSA_PROBLEMS, sql=SQL_PROBLEMS,
                           languages=LANGUAGE_TRACKS,
                           progress=progress, solved_count=solved_count, attempts=attempts,
                           credit_score=credit_score, current_username=session.get("username", "Student"),
                           total=len(DSA_PROBLEMS) + len(SQL_PROBLEMS))


@app.route("/studio")
def studio():
    return render_template("studio.html", languages=available_runtimes(), project_dir=str(BASE_DIR),
                           current_username=session.get("username", "Student"))


@app.route("/api/run", methods=["POST"])
def run_code():
    payload = request.get_json(silent=True) or {}
    result = execute(payload.get("language", "python"), payload.get("source", ""),
                     payload.get("stdin", ""))
    result["credits_awarded"] = 1 if result.get("ok") else 0
    award_credits(session["user_id"], result["credits_awarded"])
    return jsonify(result)


@app.route("/api/terminal", methods=["POST"])
def run_terminal_command():
    if request.remote_addr not in {"127.0.0.1", "::1"}:
        abort(403)
    payload = request.get_json(silent=True) or {}
    result = execute_terminal_command(payload.get("command", ""), payload.get("cwd") or BASE_DIR)
    result["credits_awarded"] = 1 if result.get("ok") else 0
    award_credits(session["user_id"], result["credits_awarded"])
    return jsonify(result)


@app.route("/language/<slug>")
def language_practice(slug):
    if slug == "sql":
        return redirect(url_for("sql", problem_id=SQL_PROBLEMS[0]["id"]))
    track = next((item for item in LANGUAGE_TRACKS if item["slug"] == slug), None)
    if track is None:
        abort(404)
    challenge = LANGUAGE_CHALLENGES.get(slug)
    if challenge is None:
        abort(404)
    questions = [
        {"title": title, "prompt": prompt, "solution": solution, "hint": tip}
        for title, prompt, solution, tip in LANGUAGE_ANSWER_SETS.get(slug, [])
    ]
    return render_template("language.html", track=track, challenge=challenge,
                           questions=questions)


@app.route("/dsa/<problem_id>", methods=["GET", "POST"])
def dsa(problem_id):
    problem = next((item for item in DSA_PROBLEMS if item["id"] == problem_id), None)
    if problem is None:
        abort(404)
    result = None
    code = problem["starter"]
    if request.method == "POST":
        code = request.form.get("code", "")
        solved, message = run_python_submission(code, problem)
        update_progress(session["user_id"], problem_id, "dsa", solved)
        credits_awarded = 10 if solved else 0
        award_credits(session["user_id"], credits_awarded)
        result = {"solved": solved, "message": message, "credits_awarded": credits_awarded}
    return render_template("exercise.html", problem=problem, kind="Python DSA", code=code,
                           result=result)


@app.route("/sql/<problem_id>", methods=["GET", "POST"])
def sql(problem_id):
    problem = next((item for item in SQL_PROBLEMS if item["id"] == problem_id), None)
    if problem is None:
        abort(404)
    result = None
    code = problem["starter"]
    if request.method == "POST":
        code = request.form.get("code", "")
        solved, message = run_sql_submission(code, problem)
        update_progress(session["user_id"], problem_id, "sql", solved)
        credits_awarded = 10 if solved else 0
        award_credits(session["user_id"], credits_awarded)
        result = {"solved": solved, "message": message, "credits_awarded": credits_awarded}
    return render_template("exercise.html", problem=problem, kind="SQL", code=code,
                           result=result)


@app.route("/hint/<problem_id>")
def hint(problem_id):
    problem = next((item for item in DSA_PROBLEMS + SQL_PROBLEMS if item["id"] == problem_id), None)
    if problem is None:
        abort(404)
    flash(problem["hint"], "hint")
    return redirect(request.referrer or url_for("index"))


if __name__ == "__main__":
    init_db()
    # Local-only: the coding studio launches code as the current OS user.
    port = int(os.environ.get("PRACTICE_LAB_PORT", "5001"))
    print(f"Practice Lab source: {Path(__file__).resolve()}")
    print(f"Language tracks: {len(LANGUAGE_TRACKS)}")
    print(f"Open http://127.0.0.1:{port}/ in your regular browser")
    app.run(host="127.0.0.1", port=port, debug=False)
