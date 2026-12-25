# Practice Lab

### A coding practice platform for learners

🌐 **[Visit Practice Lab](https://pasta-dental-deer.abasthan.app/)**  
💻 **[GitHub Repository](https://github.com/123srijan/practice-lab)**

---

## Overview

Practice Lab is a Flask and SQLite based learning platform designed to help students strengthen their programming fundamentals, data structures, algorithms, and SQL skills.

It provides structured exercises, guided hints, reference solutions, progress tracking, and language exploration in a responsive interface.

## Key Features

- **Student Accounts** — Registration, login, and personalized progress.
- **Python DSA** — 7 exercises covering fundamental algorithms and data structures.
- **SQL Practice** — 5 exercises using a sample employee database.
- **Language Tracks** — 19 programming language tracks with practice questions and solutions.
- **Learning Assistance** — Progressive hints, examples, and complexity explanations.
- **Progress Dashboard** — Bookmarks, practice history, credits, and exercise filters.
- **Coding Studio** — Local code execution and runtime detection.

## Online Demo

The hosted demo provides access to learning content and read-only SQL practice.

Python execution and the PowerShell terminal are available only in the local version. Hosted progress may be temporary.

**[Open the Online Demo](https://pasta-dental-deer.abasthan.app/)**

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Backend and application logic |
| Flask | Web framework |
| SQLite | Data storage |
| HTML & CSS | Interface and responsive design |
| JavaScript | Interactive features |
| Gunicorn | Hosted application server |

## Local Installation

### Requirements

- Python 3.10 or newer
- pip

### 1. Clone the repository

```bash
git clone https://github.com/123srijan/practice-lab.git
cd practice-lab
```

### 2. Create a virtual environment

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Start the application

```bash
python app.py
```

### 5. Open Practice Lab

[http://127.0.0.1:5001](http://127.0.0.1:5001)

The SQLite database is initialized automatically on first startup.

## Run Tests

```bash
python -m unittest discover -s tests -v
```

## Project Structure

```text
practice-lab/
├── app.py
├── runner.py
├── wsgi.py
├── requirements.txt
├── Procfile
├── README.md
├── static/
│   └── style.css
├── templates/
│   ├── auth.html
│   ├── error.html
│   ├── exercise.html
│   ├── index.html
│   ├── language.html
│   └── studio.html
└── tests/
    └── test_practice_lab.py
```

## Hosted Deployment

The hosted demo uses the `wsgi.py` entry point.

**Build command**

```text
pip install -r requirements.txt
```

**Start command**

```text
gunicorn wsgi:app --bind 0.0.0.0:8080
```

## Development Notes

The local Coding Studio runs programs and PowerShell commands with the local user's permissions. Use it only with trusted code and keep the local application bound to localhost.

## Author

**123srijan**

[GitHub Profile](https://github.com/123srijan)

---

**[Visit Practice Lab](https://pasta-dental-deer.abasthan.app/)** · [Source Code](https://github.com/123srijan/practice-lab)
