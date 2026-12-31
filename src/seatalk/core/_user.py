from seatalk.core._utils import SeatalkObject


class User(SeatalkObject):
    # user_id: str # keep it strict now
    seatalk_id: str
    employee_code: str | None
    email: str | None

    def __init__(
        self,
        seatalk_id: str,
        employee_code: str | None = None,
        email: str | None = None,
    ):
        self.seatalk_id = seatalk_id
        self.employee_code = employee_code
        self.email = email

    @property
    def user_id(self) -> str:
        assert self.seatalk_id != ""
        return self.seatalk_id
