class Stack: #for undo
    def __init__(self):
        self.actions = []

    def push(self, action):
        self.actions.append(action)

    def pop(self):
        if self.is_empty():
            return "stack is empty"
        return self.actions.pop()

    def peek(self):
        if self.is_empty():
            return "stack is empty"
        return self.actions[-1]

    def is_empty(self):
        return len(self.actions) == 0
