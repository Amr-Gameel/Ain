"""Locating and decoding the ``__ain_symbols`` table inside a built image.

The table is emitted into ``.rdata`` behind ``--رموز`` and carries no export,
so there is no symbol to look it up by.  It is found by shape instead: a count
followed by that many entries whose addresses land inside ``.text`` and whose
name offsets chain together exactly.  That combination is specific enough that
a false positive would have to be a deliberate forgery -- an earlier, looser
version of this search matched a trait vtable, which is also an array of
``.text`` pointers.
"""

from __future__ import annotations

import struct
from typing import List, Optional, Tuple

#: ``(address, length, name)`` for one function.
Row = Tuple[int, int, str]

MAX_FUNCTIONS = 1 << 16
MAX_FUNCTION_BYTES = 1 << 20
MAX_NAME_BYTES = 512


def find_table(data: bytes, image) -> Optional[Tuple[int, int, List[Row]]]:
    """``(image base, file offset, rows)``, or ``None`` if there is no table."""
    sections = {s.name: s for s in image.sections}
    if ".rdata" not in sections or ".text" not in sections:
        return None
    base = image.optional.image_base
    rdata, text = sections[".rdata"], sections[".text"]
    low = base + text.virtual_address
    high = low + text.virtual_size
    end = rdata.pointer_to_raw_data + min(rdata.virtual_size, rdata.size_of_raw_data)

    for start in range(rdata.pointer_to_raw_data, end - 8, 8):
        count = struct.unpack_from("<Q", data, start)[0]
        if not 0 < count < MAX_FUNCTIONS or start + 8 + 16 * count > end:
            continue
        rows: List[Row] = []
        # Name offsets are relative to the table and laid out back to back, so
        # each one is predictable from the last -- the property that makes this
        # search safe.
        expected = 8 + 16 * count
        for i in range(count):
            address, length, name_at = struct.unpack_from(
                "<QII", data, start + 8 + 16 * i
            )
            if not low <= address < high:
                break
            if not 0 < length < MAX_FUNCTION_BYTES or name_at != expected:
                break
            if start + name_at + 4 > end:
                break
            size = struct.unpack_from("<I", data, start + name_at)[0]
            if not 0 < size < MAX_NAME_BYTES or start + name_at + 4 + size > end:
                break
            try:
                name = data[start + name_at + 4:start + name_at + 4 + size].decode("utf-8")
            except UnicodeDecodeError:
                break
            rows.append((address, length, name))
            expected = name_at + 4 + size
        if len(rows) == count:
            return base, start, rows
    return None
