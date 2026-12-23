from time import time

from conversations.states import ConversationState


class SessionStore:

    def __init__(self, timeout=600):
        self._sessions = {}
        self.timeout = timeout

    def touch(self, sender):

        if sender not in self._sessions:
            self._sessions[sender] = {
                "step": ConversationState.IDLE,
                "timestamp": time()
            }
        else:
            self._sessions[sender]["timestamp"] = time()

        return self._sessions[sender]

    def get_session(self, sender):
        return self._sessions[sender]

    def get_state(self, sender):
        return self.get_session(sender)["step"]

    def set_state(self, sender, state):
        self.get_session(sender)["step"] = state

    def remove(self, sender):
        self._sessions.pop(sender, None)

    def cleanup_expired(self):

        now = time()

        expired = [
            sender
            for sender, session in self._sessions.items()
            if now - session.get("timestamp", 0) > self.timeout
        ]

        for sender in expired:
            self.remove(sender)

        return len(expired)