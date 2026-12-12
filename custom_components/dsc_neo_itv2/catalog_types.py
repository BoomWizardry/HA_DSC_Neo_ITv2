"""Types of the panel maintenance catalog: areas (page tabs) and settings."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

PARTITION_BITS: dict[int, str] = {n: f"Partition {n}" for n in range(1, 9)}


@dataclass(frozen=True)
class Area:
    """One tab of the DSC Panel page (and one read session)."""

    key: str
    title: str
    icon: str
    # Which items the area has: "zones" (enabled zones), "partitions"
    # (enabled partitions), "keypads", "pgm" (on-board PGM outputs),
    # "receivers" (monitoring receivers 1-4) or "single" (one item,
    # `item_title`), "users" (programmed users, [*][5]), "schedules"
    # (PGM schedules 1-4), "holidays" (holiday groups 1-4), "modules"
    # ([900] slots; after a read only the enrolled ones).
    items: str
    item_title: str = ""
    # Shown only, never offered for change (now or in phase 2).
    locked: bool = False
    # Shown inside another area's tab instead of its own (wireless -> zones).
    merged_into: str = ""
    # Shown on a locked area: why it is shown only.
    lock_note: str = ""




    def describe_in(self, value: Any, values: Mapping[str, Any]) -> str:
        """Like :meth:`describe`, with option names from `bits_by` when the
        other setting of the same item (``values``: key -> decoded value)
        names a known variant."""
        if self.kind == "bits" and self.bits_by and value is not None:
            other, table = self.bits_by
            names = table.get(values.get(other)) if isinstance(values.get(other), int) else None
            if names is not None:
                return ", ".join(names.get(n, f"Option {n}") for n in value) or "none"
        return self.describe(value)


@dataclass(frozen=True)
class Setting:
    """One installer setting of an area item (a zone, keypad or partition)."""

    key: str
    title: str
    area: str
    section: Callable[[int], tuple[int, ...]]
    # "choice" | "number" | "bits" | "ip" | "hhmm" | "text" | "label" | "hex"
    # | "dates" | "version" (the last five decode to display strings)
    kind: str
    size: int = 1               # bytes this setting occupies
    read_count: int = 1         # count to request (block reads)
    offset: int = 0             # position inside the returned block
    choices: Mapping[int, str] | None = None
    bits: Mapping[int, str] | None = None
    minimum: int = 0
    maximum: int = 255
    unit: str | None = None
    digits: int = 2             # value prefix width for choices; 0 = name only
    verified: bool = False
    source: str = ""
    help: str = ""
    # Option names that depend on another setting of the same item:
    # (other key, {other value: {option: name}}); `bits` is the fallback.
    bits_by: tuple[str, Mapping[int, Mapping[int, str]]] | None = None

    def read(self, item: int) -> tuple[tuple[int, ...], int]:
        """The (section address, count) to request for ``item``."""
        return self.section(item), self.read_count

    def decode(self, data: bytes | None) -> Any:
        """Value from the raw answer: int, or a sorted list of bit numbers."""
        if self.kind == "text":
            # Labels: UTF-8 text, padding collapsed (empty answer = no label).
            return None if data is None else " ".join(data.decode("utf-8", "replace").split())
        if self.kind in ("label", "hex", "dates", "version"):
            if data is None:
                return None
            chunk = data[self.offset:self.offset + self.size] if self.size > 1 else data
            return {"label": label_text, "hex": hex_digits, "dates": holiday_dates,
                    "version": version_text}[self.kind](chunk)
        if data is None or len(data) < self.offset + 1:
            return None
        chunk = data[self.offset:self.offset + self.size]
        if self.kind == "bits":
            # Option N = bit N-1, LSB first, one byte per 8 options (confirmed
            # at the keypad on [002] zone 6: 0xad 0x00 = 1, 3, 4, 6, 8).
            assert self.bits is not None
            return sorted(
                n for n in self.bits
                if (n - 1) // 8 < len(chunk) and chunk[(n - 1) // 8] & (1 << ((n - 1) % 8))
            )
        if self.kind == "hhmm":
            # Keypad entry HHMM: two binary bytes, hour then minute. Seen on
            # the panel 2026-12-12: [377][004] = 63 63 = 99:99 ("not used").
            if len(chunk) < 2:
                return None
            return f"{chunk[0]:02d}:{chunk[1]:02d}"
        if self.kind == "ip":
            if len(chunk) < 4:
                return None
            return ".".join(str(b) for b in chunk[:4])
        if len(chunk) < self.size:
            return None
        if self.size == 1:
            return chunk[0]
        return int.from_bytes(chunk, "big")

    def describe(self, value: Any) -> str:
        """Human text for a decoded value."""
        if value is None:
            return "no answer"
        if self.kind == "hhmm":
            return "not used (99:99)" if value == "99:99" else value
        if self.kind in ("text", "label"):
            return value or "(no name)"
        if self.kind in ("hex", "dates", "version"):
            return value or "none"
        if self.kind == "bits":
            assert self.bits is not None
            return ", ".join(self.bits[n] for n in value) or "none"
        if self.kind == "choice":
            assert self.choices is not None
            name = self.choices.get(value)
            if self.digits == 0:
                return name or f"{value} (unknown)"
            prefix = f"{value:0{self.digits}d}"
            return f"{prefix} {name}" if name else f"{prefix} (unknown)"
        return f"{value} {self.unit}" if self.unit else str(value)

    def describe_in(self, value: Any, values: Mapping[str, Any]) -> str:
        """Like :meth:`describe`, with option names from `bits_by` when the
        other setting of the same item (``values``: key -> decoded value)
        names a known variant."""
        if self.kind == "bits" and self.bits_by and value is not None:
            other, table = self.bits_by
            variant = values.get(other)
            names = table.get(variant) if isinstance(variant, int) else None
            if names is not None:
                return ", ".join(names.get(n, f"Option {n}") for n in value) or "none"
        return self.describe(value)


def label_text(data: bytes) -> str:
    """A [000] label: UTF-16BE (NeoHub: 28 chars, 2 bytes each) or one byte
    per character; spaces and padding collapsed. ⚠️ Which one the TL280
    returns is checked on the first read: both are accepted."""
    if len(data) >= 2 and len(data) % 2 == 0 and all(b == 0 for b in data[0::2]):
        text = data.decode("utf-16-be", "replace")
    else:
        text = data.decode("latin-1")
    text = "".join(c if c.isprintable() else " " for c in text)
    return " ".join(text.split())


def hex_digits(data: bytes) -> str:
    """All hex digits (call waiting string: default DB70EF, D/E/F are
    dialling symbols, so nothing is cut)."""
    return data.hex().upper()


def holiday_dates(data: bytes) -> str:
    """Holiday dates, 3 bytes each as MM DD YY (BCD, keypad entry MMDDYY).
    Unprogrammed entries (00 or FF month) are skipped. ⚠️ BCD assumed."""
    out = []
    for i in range(0, len(data) - 2, 3):
        mm, dd, yy = (f"{b:02x}" for b in data[i:i + 3])
        if mm in ("00", "ff") or not (mm.isdigit() and dd.isdigit() and yy.isdigit()):
            continue
        out.append(f"20{yy}-{mm}-{dd}")
    return ", ".join(out)


def version_text(data: bytes) -> str:
    """[900] module information: raw bytes until the layout is confirmed
    (model number, software version, hardware revision; "1234" = 12.34)."""
    return data.hex(" ")
