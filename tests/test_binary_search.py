from dataclasses import dataclass
from src.dsa.binary_search import binary_search


@dataclass
class Loan:
    loan_id: str
    item_id: str
    due_at: str
    quantity: int = 1

def test_binary_search():
    # Plain sorted list without key
    nums = [10, 20, 30, 40, 50, 60]
    assert binary_search(nums, 10) == 0
    assert binary_search(nums, 60) == 5
    assert binary_search(nums, 40) == 3
    assert binary_search(nums, 35) == -1
    assert binary_search([], 10) == -1

    # Sorted list of Loan objects searched by loan_id via key
    sorted_loans = [
        Loan(loan_id="L-001", item_id="ITM-1", due_at="2026-12-05"),
        Loan(loan_id="L-004", item_id="ITM-2", due_at="2026-12-07"),
        Loan(loan_id="L-009", item_id="ITM-3", due_at="2026-12-10"),
        Loan(loan_id="L-012", item_id="ITM-4", due_at="2026-12-12"),
    ]
    idx = binary_search(sorted_loans, "L-009", key=lambda loan: loan.loan_id)
    assert idx == 2
    assert sorted_loans[idx].item_id == "ITM-3"
    assert binary_search(sorted_loans, "L-999", key=lambda loan: loan.loan_id) == -1

    print("test_binary_search passed!")


if __name__ == "__main__":
    test_binary_search()