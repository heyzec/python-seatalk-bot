# pyright: reportAny=false
from __future__ import annotations

import abc
from typing import Any, override

from seatalk.core.constants import ParseMode


class CardElement(abc.ABC):
    # tag required by API
    name: str = None  # pyright: ignore[reportAssignmentType]

    def __init_subclass__(cls):
        super().__init_subclass__()
        if cls.name is None:  # pyright: ignore[reportUnnecessaryComparison]
            raise TypeError(f"{cls.__name__} must define name")

    def encode(self) -> dict[str, Any] | list[Any]: ...


class Title(CardElement):
    name = "title"

    def __init__(self, text: str):
        self.text = text

    @override
    def encode(self):
        return {
            "text": self.text,
        }


class Description(CardElement):
    name = "description"

    def __init__(self, text: str, parse_mode: ParseMode = ParseMode.PLAIN):
        self.text = text
        self.format = parse_mode

    @override
    def encode(self):
        return {
            "format": self.format,
            "text": self.text,
        }


class Button(CardElement):
    """Similar to telegram.InlineKeyboardButton.
    Exactly one of the optional fields must be used to specify type of the button."""

    name = "button"

    def __init__(
        self, text: str, url: str | None = None, callback_data: str | None = None
    ):
        if bool(url) + bool(callback_data) != 1:
            raise Exception("Exactly one of the optional fields must be specified.")
        self.text = text
        self.url = url
        self.callback_data = callback_data

    @override
    def encode(self):
        if self.url is not None:
            return {
                "button_type": "redirect",
                "text": self.text,
                # Currently link on both mobile and desktop will be same
                "mobile_link": {
                    "type": "web",
                    "path": self.url,
                },
                "desktop_link": {
                    "type": "web",
                    "path": self.url,
                },
            }
        return {
            "button_type": "callback",
            "text": self.text,
            "value": self.callback_data,
        }


class Image(CardElement):
    name = "image"

    def __init__(self, content: str):
        self.content = content

    @override
    def encode(self):
        return {
            "content": self.content,
        }


class ButtonGroup(CardElement):
    name = "button_group"

    def __init__(self, buttons: list[Button]):
        self.buttons = buttons

    @override
    def encode(self):
        return [button.encode() for button in self.buttons]


class Card:
    def __init__(self, elements: list[CardElement]):
        self.elements = elements

    def encode(self):
        return {
            "tag": "interactive_message",
            "interactive_message": {
                "elements": [
                    {
                        "element_type": element.name,
                        element.name: element.encode(),
                    }
                    for element in self.elements
                ],
            },
        }


def build_card_message(
    text: str | None,
    card: Card | None,
    parse_mode: ParseMode = ParseMode.PLAIN,
    reply_to_message_id: str | None = None,
) -> dict[str, Any]:
    """Text-only messages are sent as a card with a single description, since
    only card messages can be updated. If both are given, the text goes first."""
    if text is None and card is None:
        raise ValueError("Either text or card must be given")
    elements: list[CardElement] = []
    if text is not None:
        elements.append(Description(text, parse_mode))
    if card is not None:
        elements.extend(card.elements)
    message = Card(elements).encode()
    if reply_to_message_id is not None:
        message["quoted_message_id"] = reply_to_message_id
    return message
