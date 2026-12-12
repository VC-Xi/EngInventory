from dataclasses import dataclass


def _get_loan_id(loan):
    if isinstance(loan, dict):
        return loan.get("loan_id")
    return getattr(loan, "loan_id", None)


class _Node:
    def __init__(self, loan):
        self.loan = loan
        self.prev = None
        self.next = None


class ActiveLoansLinkedList:
    def __init__(self):
        self.head = None
        self.tail = None

    def insert(self, loan):
        node = _Node(loan)
        if not self.head:
            self.head = self.tail = node
        else:
            node.prev = self.tail
            self.tail.next = node
            self.tail = node

    def remove(self, loan_id):
        cur = self.head
        while cur:
            if _get_loan_id(cur.loan) == loan_id:
                if cur.prev:
                    cur.prev.next = cur.next
                else:
                    self.head = cur.next
                if cur.next:
                    cur.next.prev = cur.prev
                else:
                    self.tail = cur.prev
                return cur.loan
            cur = cur.next
        return None

    def traverse(self, visit=None):
        items = []
        cur = self.head
        while cur:
            items.append(cur.loan)
            if visit:
                visit(cur.loan)
            cur = cur.next
        return items


@dataclass
class Loan:
    loan_id: str
    item_id: str
    quantity: int


ll = ActiveLoansLinkedList()

# 1. Insert a dict and two Loan objects
ll.insert({"loan_id": "L-1", "item_id": "ITEM-1", "quantity": 1})
ll.insert(Loan(loan_id="L-2", item_id="ITEM-2", quantity=2))
ll.insert(Loan(loan_id="L-3", item_id="ITEM-3", quantity=1))

print("After insert:", [_get_loan_id(x) for x in ll.traverse()])

# 2. Remove middle ("L-2"), then head ("L-1"), then tail ("L-3")
removed_mid = ll.remove("L-2")
print("Removed middle:", _get_loan_id(removed_mid), "-> Remaining:", [_get_loan_id(x) for x in ll.traverse()])

removed_head = ll.remove("L-1")
print("Removed head:", _get_loan_id(removed_head), "-> Remaining:", [_get_loan_id(x) for x in ll.traverse()])

removed_tail = ll.remove("L-3")
print("Removed tail:", _get_loan_id(removed_tail), "-> Remaining:", [_get_loan_id(x) for x in ll.traverse()])

# 3. Remove non-existent ID
print("Remove missing:", ll.remove("L-999"))