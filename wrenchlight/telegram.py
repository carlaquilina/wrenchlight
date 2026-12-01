"""BMW-FAST telegram framing (KWP2000 over the BMW diagnostic link).

Layout (as used by INPA-style K+DCAN interfaces on E-series cars):

    [fmt] [target] [source] ([len]) [data ...] [checksum]

fmt   = 0x80 | length when length <= 0x3F (physical addressing)
        0xC0 | length for functional addressing
        0x80 alone means an extra length byte follows the source byte; if that byte
        is 0, a 16-bit length follows (big-endian). Same rule as EdiabasLib's
        TelLengthBmwFast (EdInterfaceBase.cs); we only decode that long form.
checksum = sum of every preceding byte, modulo 256
"""
from __future__ import annotations

from dataclasses import dataclass

TESTER = 0xF1


class TelegramError(ValueError):
    pass


@dataclass(frozen=True)
class Telegram:
    target: int
    source: int
    data: bytes

    def hex(self) -> str:
        return encode(self.target, self.data, self.source).hex(" ").upper()


def checksum(buf: bytes) -> int:
    return sum(buf) & 0xFF


def encode(target: int, data: bytes, source: int = TESTER) -> bytes:
    data = bytes(data)
    n = len(data)
    if n == 0:
        raise TelegramError("empty telegram")
    if n <= 0x3F:
        head = bytes([0x80 | n, target & 0xFF, source & 0xFF])
    elif n <= 0xFF:
        head = bytes([0x80, target & 0xFF, source & 0xFF, n])
    else:
        raise TelegramError("telegram too long: %d bytes" % n)
    body = head + data
    return body + bytes([checksum(body)])


def decode(buf: bytes) -> tuple[Telegram | None, int]:
    """Decode one telegram from the start of buf.

    Returns (telegram, bytes_consumed). If buf holds only part of a telegram,
    returns (None, 0). Raises TelegramError on a malformed frame, in which
    case the caller should drop one byte and resync.
    """
    if len(buf) < 4:
        return None, 0
    fmt = buf[0]
    if fmt & 0x80 == 0:
        raise TelegramError("bad format byte %02X" % fmt)
    n = fmt & 0x3F
    hdr = 3
    if n == 0:
        n = buf[3]
        hdr = 4
        if n == 0:  # 16-bit length form
            if len(buf) < 6:
                return None, 0
            n = (buf[4] << 8) | buf[5]
            hdr = 6
            if n == 0:
                raise TelegramError("zero length")
    total = hdr + n + 1
    if len(buf) < total:
        return None, 0
    frame = bytes(buf[:total])
    if checksum(frame[:-1]) != frame[-1]:
        raise TelegramError("checksum mismatch in %s" % frame.hex(" "))
    return Telegram(frame[1], frame[2], frame[hdr:hdr + n]), total


class StreamDecoder:
    """Accumulates bytes from a socket and yields complete telegrams."""

    def __init__(self) -> None:
        self.buf = bytearray()
        self.dropped = 0

    def feed(self, chunk: bytes) -> list[Telegram]:
        self.buf.extend(chunk)
        out: list[Telegram] = []
        while self.buf:
            try:
                tel, used = decode(bytes(self.buf))
            except TelegramError:
                del self.buf[0]
                self.dropped += 1
                continue
            if tel is None:
                break
            del self.buf[:used]
            out.append(tel)
        return out
