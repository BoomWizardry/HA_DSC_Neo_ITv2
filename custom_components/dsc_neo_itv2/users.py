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


def _batches(count: int, size: int) -> list[tuple[int, int]]:
    return [(start, min(size, count - start + 1)) for start in range(1, count + 1, size)]


def user_requests(max_users: int) -> list[tuple[Any, type]]:
    """Configuration requests for users 1..max_users (no access codes)."""
    requests: list[tuple[Any, type]] = []
    for request_type, reply_type in (
        (UserCodeConfigurationReadRequest, UserCodeConfigurationReadResponse),
        (AccessCodeAttributeReadRequest, AccessCodeAttributeReadResponse),
        (AccessCodePartitionAssignmentReadRequest, AccessCodePartitionAssignmentReadResponse),
    ):
        for start, count in _batches(max_users, BATCH):
            requests.append((request_type(command_sequence=0, **_range(request_type, start, count)),
                             reply_type))
    for start, count in _batches(max_users, LABEL_BATCH):
        requests.append((CommandRequestMessage(
            command_sequence=0,
            request=NotificationLabelText(
                collection=0xD9, start=start, end=start + count - 1, labels=(),
            ),
        ), NotificationLabelText))
    return requests


def _range(request_type: type, start: int, count: int) -> dict[str, int]:
    if request_type is UserCodeConfigurationReadRequest:
        return {"user_code_start": start, "user_code_count": count}
    return {"access_code_start": start, "access_code_count": count}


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


def programmed_users(answers: dict[tuple[tuple[int, ...], int], bytes],
                     max_users: int) -> list[int] | None:
    """Users with a PIN or tag; None when the panel gave no code types."""
    types = {
        user: raw[0] for user in range(1, max_users + 1)
        if (raw := answers.get(((_CODE_TYPE, user), 1)))
    }
    if not types:
        return None
    return sorted(user for user, kind in types.items() if kind)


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
