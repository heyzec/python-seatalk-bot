from __future__ import annotations

from typing import Any


class Mention:
    """A user tagged in a message's text."""

    def __init__(
        self,
        username: str,
        seatalk_id: str,
        employee_code: str = "",
        email: str = "",
        location: int = 0,
        length: int = 0,
    ):
        self.username = username
        self.seatalk_id = seatalk_id
        self.employee_code = employee_code
        self.email = email
        self.location = location
        self.length = length

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Mention:
        return cls(
            username=d["username"],
            seatalk_id=d["seatalk_id"],
            employee_code=d.get("employee_code", ""),
            email=d.get("email", ""),
            location=d.get("location", 0),
            length=d.get("length", 0),
        )


type Entity = Mention
