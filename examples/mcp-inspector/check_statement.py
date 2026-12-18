"""Find the first mismatch in five fictional single-call billing requests.

Each request is for the same member. Amounts are in cents. For this exercise
the customer wants exactly two named charges. The replies are structured
records so we can compare them directly, without interpreting prose.
"""

EXPECTED = {"plan": 800, "storage": 200}


def first_mismatch(tool, result, reply):
    if tool != "fetch_user_data":
        return "check tool choice"
    if result != EXPECTED:
        return "check tool result"
    if reply != EXPECTED:
        return "check final answer"
    return "match"


def main():
    directory = {"display_name": "Example"}
    billing = {"plan": 800, "storage": 200}
    total = {"total": 1000}
    cases = [
        ("Directory lookup", "get_user_info", directory, directory),
        ("Total from billing", "fetch_user_data", total, total),
        ("Total in reply", "fetch_user_data", billing, total),
        ("Swapped charges", "fetch_user_data", billing, {"plan": 200, "storage": 800}),
        ("Itemized reply", "fetch_user_data", billing, {"storage": 200, "plan": 800}),
    ]
    for label, tool, result, reply in cases:
        print(f"{label}: {first_mismatch(tool, result, reply)}")


if __name__ == "__main__":
    main()
