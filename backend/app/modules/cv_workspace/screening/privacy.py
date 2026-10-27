import re

SENSITIVE = re.compile(
    r"\b(gender|sex|religion|marital|date of birth|birth date|dob|nationality|ethnicity|race|disability|pregnan\w*|sexual orientation)\b"
    r"|\bage\s*(?::|=|\bis\b)\s*\d+|\b\d{1,3}\s*years?\s*old\b|\bi am (?:male|female)\b",
    re.I,
)
