"""DSC Panel page: the keypad's user menu ([*][5]), read-only.

Users are not installer sections: ITv2 reads them with their own
configuration commands (user code configuration, access code attributes,
partition assignment) and the label request for collection 0xD9. The
answers are turned into the same (address -> bytes) shape as section reads,
under pseudo addresses that are never sent to the panel (negative first
number), so the page, snapshots and compare treat users like any area.

The access codes themselves are never read here; only the Codes tab reads
them, after the installer code and the master code (see panel.py).
"""
from __future__ import annotations

from typing import Any

from .catalog_types import PARTITION_BITS, Setting
from .dsc_itv2.messages import (
    AccessCodeAttributeReadRequest,
    AccessCodeAttributeReadResponse,
    AccessCodePartitionAssignmentReadRequest,
    AccessCodePartitionAssignmentReadResponse,
    AccessCodeReadRequest,
    AccessCodeReadResponse,
    CommandRequestMessage,
    NotificationLabelText,
    UserCodeConfigurationReadRequest,
    UserCodeConfigurationReadResponse,
)

# Neo HS2064 has 95 user codes; the panel reports its own number in the
# system capabilities (``coordinator.max_users``).
DEFAULT_MAX_USERS = 95
BATCH = 16
LABEL_BATCH = 8

_CODE_TYPE, _ATTRIBUTES, _PARTITIONS, _LABEL = -1, -2, -3, -4

CODE_TYPE_CHOICES = {0: "Not programmed", 1: "PIN", 2: "Proximity tag"}
# PanelUserAttributes (one byte per user); options 5 and 6 are not used.
USER_ATTRIBUTE_BITS = {
    1: "Supervisor",
    2: "Duress code",
    3: "Can bypass zones",
    4: "Remote access",
    7: "Bell squawk",
    8: "One-time use",
}

USER_SETTINGS: tuple[Setting, ...] = (
    Setting("user_label", "Name", "users", lambda u: (_LABEL, u), "text",
            source="[*][5] label (label request 0xD9)",
            help="The user's name as the keypad shows it."),
    Setting("user_code_type", "Code", "users", lambda u: (_CODE_TYPE, u), "choice",
            choices=CODE_TYPE_CHOICES, digits=0,
            source="[*][5] (ITv2 user code configuration)",
            help="PIN, proximity tag or not programmed. The code itself is only on the "
                 "Codes tab."),
    Setting("user_partitions", "Partitions", "users", lambda u: (_PARTITIONS, u), "bits",
            bits=PARTITION_BITS,
            source="[*][5] (ITv2 access code partition assignment)",
            help="Partitions this user can arm and disarm."),
    Setting("user_attributes", "Attributes", "users", lambda u: (_ATTRIBUTES, u), "bits",
            bits=USER_ATTRIBUTE_BITS,
            source="[*][5] (ITv2 access code attributes)",
            help="Supervisor users can program other users; a duress code sends a "
                 "silent duress alarm."),
)


# The scan stops after the first empty user and EMPTY_RUN - 1 more empty
# users in a row (user, 2026-12-12: "after the first not found user check
# 10 more"); a programmed user in between starts the count again.
EMPTY_RUN = 11
TYPE_BATCH = 8
# Without code types (the panel refused them) the first users are shown.
FALLBACK_USERS = 16


def _runs(users: list[int], size: int) -> list[tuple[int, int]]:
    """Consecutive users grouped into (start, count) runs of at most ``size``."""
    runs: list[tuple[int, int]] = []
    for user in users:
        if runs and runs[-1][0] + runs[-1][1] == user and runs[-1][1] < size:
            runs[-1] = (runs[-1][0], runs[-1][1] + 1)
        else:
            runs.append((user, 1))
    return runs


class UserScan:
    """Planner for ``coordinator.async_read_config``: the user menu, no codes.

    First the code types from user 1 in batches, until EMPTY_RUN empty users
    in a row (or the panel's last user); then names, partitions and
    attributes for the programmed users only.
    """

    def __init__(self, max_users: int) -> None:
        self.max_users = max_users
        self.types: dict[int, int] = {}
        self.programmed: list[int] = []
        self.types_answered = False
        self._next = 1
        self._run = 0
        self._done_types = False
        self._details: list[tuple[Any, type]] | None = None
        self._sent_types = 0

    def __call__(self, replies: list[Any]) -> tuple[Any, type] | None:
        if not self._done_types:
            if self._sent_types and len(replies) == self._sent_types:
                self._take_types(replies[-1])
            if not self._done_types:
                count = min(TYPE_BATCH, self.max_users - self._next + 1)
                self._sent_types += 1
                return (UserCodeConfigurationReadRequest(
                    command_sequence=0, user_code_start=self._next, user_code_count=count,
                ), UserCodeConfigurationReadResponse)
        if self._details is None:
            self._details = self._detail_requests()
        index = len(replies) - self._sent_types
        return self._details[index] if index < len(self._details) else None

    def _take_types(self, reply: Any) -> None:
        if not isinstance(reply, UserCodeConfigurationReadResponse):
            self._done_types = True   # refused or no answer: fall back
            return
        self.types_answered = True
        width = reply.data_width or 1
        for i in range(reply.user_code_count):
            raw = reply.code_types[i * width:(i + 1) * width]
            if not raw:
                break
            user = reply.user_code_start + i
            self.types[user] = raw[0]
            if raw[0]:
                self.programmed.append(user)
                self._run = 0
            else:
                self._run += 1
            if self._run >= EMPTY_RUN:
                self._done_types = True
                return
        self._next = reply.user_code_start + reply.user_code_count
        if self._next > self.max_users or not reply.user_code_count:
            self._done_types = True

    def _detail_requests(self) -> list[tuple[Any, type]]:
        users = self.programmed if self.types_answered else list(
            range(1, min(FALLBACK_USERS, self.max_users) + 1))
        requests: list[tuple[Any, type]] = []
        for start, count in _runs(users, BATCH):
            requests.append((AccessCodeAttributeReadRequest(
                command_sequence=0, access_code_start=start, access_code_count=count,
            ), AccessCodeAttributeReadResponse))
            requests.append((AccessCodePartitionAssignmentReadRequest(
                command_sequence=0, access_code_start=start, access_code_count=count,
            ), AccessCodePartitionAssignmentReadResponse))
        for start, count in _runs(users, LABEL_BATCH):
            requests.append((CommandRequestMessage(
                command_sequence=0,
                request=NotificationLabelText(
                    collection=0xD9, start=start, end=start + count - 1, labels=(),
                ),
            ), NotificationLabelText))
        return requests


def _per_user(start: int, count: int, width: int, data: bytes) -> dict[int, bytes]:
    width = width or 1
    return {
        start + i: data[i * width:(i + 1) * width]
        for i in range(count)
        if len(data) >= (i + 1) * width
    }


def user_answers(replies: list[Any]) -> tuple[dict[tuple[tuple[int, ...], int], bytes],
                                              list[int]]:
    """Pseudo-section answers from the replies, plus the refusal codes seen."""
    answers: dict[tuple[tuple[int, ...], int], bytes] = {}
    refused: list[int] = []
    for reply in replies:
        if isinstance(reply, int):
            refused.append(reply)
        elif isinstance(reply, UserCodeConfigurationReadResponse):
            for user, raw in _per_user(reply.user_code_start, reply.user_code_count,
                                       reply.data_width, reply.code_types).items():
                answers[((_CODE_TYPE, user), 1)] = raw
        elif isinstance(reply, AccessCodeAttributeReadResponse):
            for user, raw in _per_user(reply.access_code_start, reply.access_code_count,
                                       reply.data_width, reply.attributes).items():
                answers[((_ATTRIBUTES, user), 1)] = raw
        elif isinstance(reply, AccessCodePartitionAssignmentReadResponse):
            for user, raw in _per_user(reply.access_code_start, reply.access_code_count,
                                       reply.data_width, reply.partition_bitmask).items():
                answers[((_PARTITIONS, user), 1)] = raw
        elif isinstance(reply, NotificationLabelText) and reply.collection == 0xD9:
            for i, label in enumerate(reply.labels):
                user = reply.start + i
                if user > reply.end:
                    break
                answers[((_LABEL, user), 1)] = " ".join(str(label).split()).encode("utf-8")
    return answers, refused


def answered_users(answers: dict[tuple[tuple[int, ...], int], bytes]) -> list[int]:
    """Users with any answer (fallback list when code types were refused)."""
    return sorted({address[1] for (address, _count) in answers})


def user_title(user: int, label: str = "") -> str:
    base = f"User {user}" + (" (master code)" if user == 1 else "")
    clean = label.strip()
    if not clean or clean.lower() in (f"user {user}", f"user {user:02d}"):
        return base
    return f"{base} {clean}"


def user_code_requests(users: list[int]) -> list[tuple[Any, type]]:
    """Access code reads for the Codes tab (only after the master check)."""
    return [
        (AccessCodeReadRequest(command_sequence=0, access_code_start=user,
                               access_code_count=1), AccessCodeReadResponse)
        for user in users
    ]


def user_code_values(users: list[int], replies: list[Any]) -> dict[int, str | None]:
    """User -> code digits (None = no answer). Never logged or stored."""
    values: dict[int, str | None] = {}
    for user, reply in zip(users, replies, strict=False):
        if isinstance(reply, AccessCodeReadResponse) and reply.access_codes:
            values[user] = str(reply.access_codes[0])
        else:
            values[user] = None
    return values
