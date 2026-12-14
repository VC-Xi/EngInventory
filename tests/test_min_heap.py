from dataclasses import dataclass
from src.dsa.min_heap import OverdueMinHeap


@dataclass
class Loan:
    loan_id: str
    item_id: str
    due_at: str
    quantity: int = 1


def test_min_heap():
    # Empty heap returns None
    empty_heap = OverdueMinHeap()
    assert empty_heap.extract_min() is None

    # heaped() + extract_min() pops earliest due_at first
    loans = [
        Loan(loan_id="L-3", item_id="OSC-1", due_at="2026-12-10"),
        Loan(loan_id="L-1", item_id="PWR-2", due_at="2026-12-01"),
        Loan(loan_id="L-2", item_id="MLT-4", due_at="2026-12-05"),
    ]
    heap = OverdueMinHeap(items=loans)
    order = []
    while True:
        item = heap.extract_min()
        if item is None:
            break
        order.append(item.loan_id)
    assert order == ["L-1", "L-2", "L-3"], f"Expected ['L-1', 'L-2', 'L-3'], got {order}"

    # insert() keeps earliest-first order dynamically on a non-empty heap
    heap_with_inserts = OverdueMinHeap(items=[
        Loan(loan_id="L-3", item_id="OSC-1", due_at="2026-12-10"),
        Loan(loan_id="L-1", item_id="PWR-2", due_at="2026-12-01"),
        Loan(loan_id="L-2", item_id="MLT-4", due_at="2026-12-05"),
    ])
    heap_with_inserts.insert(Loan(loan_id="L-0", item_id="CAM-1", due_at="2026-11-28"))
    heap_with_inserts.insert(Loan(loan_id="L-4", item_id="KIT-9", due_at="2026-12-15"))

    assert heap_with_inserts.extract_min().loan_id == "L-0"
    assert heap_with_inserts.extract_min().loan_id == "L-1"
    assert heap_with_inserts.extract_min().loan_id == "L-2"
    assert heap_with_inserts.extract_min().loan_id == "L-3"
    assert heap_with_inserts.extract_min().loan_id == "L-4"
    assert heap_with_inserts.extract_min() is None

    dict_heap = OverdueMinHeap(
        items=[
            {"loan_id": "D-2", "due_at": "2026-12-08"},
            {"loan_id": "D-1", "due_at": "2026-12-02"},
        ],
        key=lambda x: x["due_at"],
    )
    assert dict_heap.extract_min()["loan_id"] == "D-1"
    assert dict_heap.extract_min()["loan_id"] == "D-2"

    print("test_min_heap passed!")


if __name__ == "__main__":
    test_min_heap()