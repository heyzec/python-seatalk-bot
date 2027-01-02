from seatalk.core._utils import SeatalkObject
from seatalk.core.constants import ChatAction


class Chat(SeatalkObject):
    @staticmethod
    def is_employee_code(chat_id: str) -> bool:
        return chat_id.isdigit()

    @staticmethod
    def join_group_and_thread_id(group_id: str, thread_id: str) -> str:
        if thread_id:
            return f"{group_id}/{thread_id}"
        return group_id

    @staticmethod
    def get_group_and_thread_id(chat_id: str) -> tuple[str, str]:
        if "/" in chat_id:
            return tuple(chat_id.split("/"))  # pyright: ignore[reportReturnType] (we know this will return a tuple of two strings)
        return chat_id, ""

    chat_id: str

    def __init__(self, chat_id: str):
        self.chat_id = chat_id

    @property
    def id(self) -> str:
        return self.chat_id

    async def send_action(self, action: str = ChatAction.TYPING) -> None:
        """Show an action, such as typing, in this chat."""
        if action != ChatAction.TYPING:
            raise ValueError(f"Unsupported chat action: {action!r}")
        await self.get_bot().send_typing(self.chat_id)
