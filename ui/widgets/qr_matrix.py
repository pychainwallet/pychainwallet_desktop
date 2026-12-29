"""QR matrix encoder."""

from __future__ import annotations

# Format-info EC values: L=1, M=0, Q=3, H=2.
EC_L, EC_M, EC_Q, EC_H = 1, 0, 3, 2
EC_BY_NAME = {"L": EC_L, "M": EC_M, "Q": EC_Q, "H": EC_H}

# GF(2^8), poly 0x11d.
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


_GEN_CACHE: dict[int, list[int]] = {}


def _generator(ec_len: int) -> list[int]:
    """Reed-Solomon generator of degree ec_len."""
    cached = _GEN_CACHE.get(ec_len)
    if cached is not None:
        return cached
    poly = [1]
    for i in range(ec_len):
        nxt = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _mul(coef, _EXP[i])
        poly = nxt
    _GEN_CACHE[ec_len] = poly
    return poly


def _rs_remainder(data: list[int], ec_len: int) -> list[int]:
    """Reed-Solomon remainder."""
    gen = _generator(ec_len)
    msg = list(data) + [0] * ec_len
    for i in range(len(data)):
        coef = msg[i]
        if coef == 0:
            continue
        for j, g in enumerate(gen):
            msg[i + j] ^= _mul(g, coef)
    return msg[-ec_len:]


# QR RS table: (blocks, total, data) per version; extra triple if block sizes differ.
# Order: L, M, Q, H.
_RS = (
    ((1, 26, 19), (1, 26, 16), (1, 26, 13), (1, 26, 9)),
    ((1, 44, 34), (1, 44, 28), (1, 44, 22), (1, 44, 16)),
    ((1, 70, 55), (1, 70, 44), (2, 35, 17), (2, 35, 13)),
    ((1, 100, 80), (2, 50, 32), (2, 50, 24), (4, 25, 9)),
    ((1, 134, 108), (2, 67, 43), (2, 33, 15, 2, 34, 16), (2, 33, 11, 2, 34, 12)),
    ((2, 86, 68), (4, 43, 27), (4, 43, 19), (4, 43, 15)),
    ((2, 98, 78), (4, 49, 31), (2, 32, 14, 4, 33, 15), (4, 39, 13, 1, 40, 14)),
    ((2, 121, 97), (2, 60, 38, 2, 61, 39), (4, 40, 18, 2, 41, 19), (4, 40, 14, 2, 41, 15)),
    ((2, 146, 116), (3, 58, 36, 2, 59, 37), (4, 36, 16, 4, 37, 17), (4, 36, 12, 4, 37, 13)),
    ((2, 86, 68, 2, 87, 69), (4, 69, 43, 1, 70, 44), (6, 43, 19, 2, 44, 20), (6, 43, 15, 2, 44, 16)),
    ((4, 101, 81), (1, 80, 50, 4, 81, 51), (4, 50, 22, 4, 51, 23), (3, 36, 12, 8, 37, 13)),
    ((2, 116, 92, 2, 117, 93), (6, 58, 36, 2, 59, 37), (4, 46, 20, 6, 47, 21), (7, 42, 14, 4, 43, 15)),
    ((4, 133, 107), (8, 59, 37, 1, 60, 38), (8, 44, 20, 4, 45, 21), (12, 33, 11, 4, 34, 12)),
    ((3, 145, 115, 1, 146, 116), (4, 64, 40, 5, 65, 41), (11, 36, 16, 5, 37, 17), (11, 36, 12, 5, 37, 13)),
    ((5, 109, 87, 1, 110, 88), (5, 65, 41, 5, 66, 42), (5, 54, 24, 7, 55, 25), (11, 36, 12, 7, 37, 13)),
    ((5, 122, 98, 1, 123, 99), (7, 73, 45, 3, 74, 46), (15, 43, 19, 2, 44, 20), (3, 45, 15, 13, 46, 16)),
    ((1, 135, 107, 5, 136, 108), (10, 74, 46, 1, 75, 47), (1, 50, 22, 15, 51, 23), (2, 42, 14, 17, 43, 15)),
    ((5, 150, 120, 1, 151, 121), (9, 69, 43, 4, 70, 44), (17, 50, 22, 1, 51, 23), (2, 42, 14, 19, 43, 15)),
    ((3, 141, 113, 4, 142, 114), (3, 70, 44, 11, 71, 45), (17, 47, 21, 4, 48, 22), (9, 39, 13, 16, 40, 14)),
    ((3, 135, 107, 5, 136, 108), (3, 67, 41, 13, 68, 42), (15, 54, 24, 5, 55, 25), (15, 43, 15, 10, 44, 16)),
    ((4, 144, 116, 4, 145, 117), (17, 68, 42), (17, 50, 22, 6, 51, 23), (19, 46, 16, 6, 47, 17)),
    ((2, 139, 111, 7, 140, 112), (17, 74, 46), (7, 54, 24, 16, 55, 25), (34, 37, 13)),
    ((4, 151, 121, 5, 152, 122), (4, 75, 47, 14, 76, 48), (11, 54, 24, 14, 55, 25), (16, 45, 15, 14, 46, 16)),
    ((6, 147, 117, 4, 148, 118), (6, 73, 45, 14, 74, 46), (11, 54, 24, 16, 55, 25), (30, 46, 16, 2, 47, 17)),
    ((8, 132, 106, 4, 133, 107), (8, 75, 47, 13, 76, 48), (7, 54, 24, 22, 55, 25), (22, 45, 15, 13, 46, 16)),
    ((10, 142, 114, 2, 143, 115), (19, 74, 46, 4, 75, 47), (28, 50, 22, 6, 51, 23), (33, 46, 16, 4, 47, 17)),
    ((8, 152, 122, 4, 153, 123), (22, 73, 45, 3, 74, 46), (8, 53, 23, 26, 54, 24), (12, 45, 15, 28, 46, 16)),
    ((3, 147, 117, 10, 148, 118), (3, 73, 45, 23, 74, 46), (4, 54, 24, 31, 55, 25), (11, 45, 15, 31, 46, 16)),
    ((7, 146, 116, 7, 147, 117), (21, 73, 45, 7, 74, 46), (1, 53, 23, 37, 54, 24), (19, 45, 15, 26, 46, 16)),
    ((5, 145, 115, 10, 146, 116), (19, 75, 47, 10, 76, 48), (15, 54, 24, 25, 55, 25), (23, 45, 15, 25, 46, 16)),
    ((13, 145, 115, 3, 146, 116), (2, 74, 46, 29, 75, 47), (42, 54, 24, 1, 55, 25), (23, 45, 15, 28, 46, 16)),
    ((17, 145, 115), (10, 74, 46, 23, 75, 47), (10, 54, 24, 35, 55, 25), (19, 45, 15, 35, 46, 16)),
    ((17, 145, 115, 1, 146, 116), (14, 74, 46, 21, 75, 47), (29, 54, 24, 19, 55, 25), (11, 45, 15, 46, 46, 16)),
    ((13, 145, 115, 6, 146, 116), (14, 74, 46, 23, 75, 47), (44, 54, 24, 7, 55, 25), (59, 46, 16, 1, 47, 17)),
    ((12, 151, 121, 7, 152, 122), (12, 75, 47, 26, 76, 48), (39, 54, 24, 14, 55, 25), (22, 45, 15, 41, 46, 16)),
    ((6, 151, 121, 14, 152, 122), (6, 75, 47, 34, 76, 48), (46, 54, 24, 10, 55, 25), (2, 45, 15, 64, 46, 16)),
    ((17, 152, 122, 4, 153, 123), (29, 74, 46, 14, 75, 47), (49, 54, 24, 10, 55, 25), (24, 45, 15, 46, 46, 16)),
    ((4, 152, 122, 18, 153, 123), (13, 74, 46, 32, 75, 47), (48, 54, 24, 14, 55, 25), (42, 45, 15, 32, 46, 16)),
    ((20, 147, 117, 4, 148, 118), (40, 75, 47, 7, 76, 48), (43, 54, 24, 22, 55, 25), (10, 45, 15, 67, 46, 16)),
    ((19, 148, 118, 6, 149, 119), (18, 75, 47, 31, 76, 48), (34, 54, 24, 34, 55, 25), (20, 45, 15, 61, 46, 16)),
)

# Alignment pattern center coordinates, versions 1..40.
_ALIGN = (
    (),
    (6, 18),
    (6, 22),
    (6, 26),
    (6, 30),
    (6, 34),
    (6, 22, 38),
    (6, 24, 42),
    (6, 26, 46),
    (6, 28, 50),
    (6, 30, 54),
    (6, 32, 58),
    (6, 34, 62),
    (6, 26, 46, 66),
    (6, 26, 48, 70),
    (6, 26, 50, 74),
    (6, 30, 54, 78),
    (6, 30, 56, 82),
    (6, 30, 58, 86),
    (6, 34, 62, 90),
    (6, 28, 50, 72, 94),
    (6, 26, 50, 74, 98),
    (6, 30, 54, 78, 102),
    (6, 28, 54, 80, 106),
    (6, 32, 58, 84, 110),
    (6, 30, 58, 86, 114),
    (6, 34, 62, 90, 118),
    (6, 26, 50, 74, 98, 122),
    (6, 30, 54, 78, 102, 126),
    (6, 26, 52, 78, 104, 130),
    (6, 30, 56, 82, 108, 134),
    (6, 34, 60, 86, 112, 138),
    (6, 30, 58, 86, 114, 142),
    (6, 34, 62, 90, 118, 146),
    (6, 30, 54, 78, 102, 126, 150),
    (6, 24, 50, 76, 102, 128, 154),
    (6, 28, 54, 80, 106, 132, 158),
    (6, 32, 58, 84, 110, 136, 162),
    (6, 26, 54, 82, 110, 138, 166),
    (6, 30, 58, 86, 114, 142, 170),
)

_EC_INDEX = {EC_L: 0, EC_M: 1, EC_Q: 2, EC_H: 3}

# Masks 0..7; True inverts the module.
_MASKS = (
    lambda r, c: (r + c) % 2 == 0,
    lambda r, c: r % 2 == 0,
    lambda r, c: c % 3 == 0,
    lambda r, c: (r + c) % 3 == 0,
    lambda r, c: (r // 2 + c // 3) % 2 == 0,
    lambda r, c: ((r * c) % 2 + (r * c) % 3) == 0,
    lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
    lambda r, c: ((r * c) % 3 + (r + c) % 2) % 2 == 0,
)


def _blocks(version: int, ec: int) -> list[tuple[int, int]]:
    """List of (full block length, data bytes) for a version and correction level."""
    raw = _RS[version - 1][_EC_INDEX[ec]]
    out: list[tuple[int, int]] = []
    for i in range(0, len(raw), 3):
        count, total, data_count = raw[i : i + 3]
        out.extend((total, data_count) for _ in range(count))
    return out


def _data_capacity(version: int, ec: int) -> int:
    return sum(data_count for _, data_count in _blocks(version, ec))


def _choose_version(nbytes: int, ec: int) -> int:
    for version in range(1, 41):
        count_bits = 8 if version <= 9 else 16
        needed = 4 + count_bits + 8 * nbytes
        if needed <= _data_capacity(version, ec) * 8:
            return version
    raise ValueError(
        f"string too long for QR ({nbytes} bytes, level { _ec_name(ec) })"
    )


def _ec_name(ec: int) -> str:
    for name, value in EC_BY_NAME.items():
        if value == ec:
            return name
    return str(ec)


class _Bits:
    def __init__(self) -> None:
        self.data = bytearray()
        self.length = 0

    def put(self, value: int, n: int) -> None:
        for shift in range(n - 1, -1, -1):
            self._put_bit((value >> shift) & 1)

    def _put_bit(self, bit: int) -> None:
        if self.length % 8 == 0:
            self.data.append(0)
        if bit:
            self.data[-1] |= 0x80 >> (self.length % 8)
        self.length += 1


def _encode_bytes(payload: bytes, version: int, ec: int) -> list[int]:
    """Payload, padding, and interleaved Reed-Solomon codes."""
    count_bits = 8 if version <= 9 else 16
    bits = _Bits()
    bits.put(0b0100, 4)  # byte mode
    bits.put(len(payload), count_bits)
    for byte in payload:
        bits.put(byte, 8)

    capacity = _data_capacity(version, ec) * 8
    if bits.length > capacity:
        raise ValueError("data does not fit the chosen QR version")

    for _ in range(min(4, capacity - bits.length)):
        bits.put(0, 1)
    while bits.length % 8:
        bits.put(0, 1)
    pad = (0xEC, 0x11)
    i = 0
    while bits.length < capacity:
        bits.put(pad[i & 1], 8)
        i += 1

    raw = list(bits.data)
    blocks = _blocks(version, ec)
    data_parts: list[list[int]] = []
    ec_parts: list[list[int]] = []
    offset = 0
    for total, data_count in blocks:
        chunk = raw[offset : offset + data_count]
        offset += data_count
        data_parts.append(chunk)
        ec_parts.append(_rs_remainder(chunk, total - data_count))

    out: list[int] = []
    max_data = max(len(part) for part in data_parts)
    max_ec = max(len(part) for part in ec_parts)
    for i in range(max_data):
        for part in data_parts:
            if i < len(part):
                out.append(part[i])
    for i in range(max_ec):
        for part in ec_parts:
            if i < len(part):
                out.append(part[i])
    return out


def _bch(data: int, poly: int, shift: int) -> int:
    rest = data << shift
    while rest.bit_length() >= poly.bit_length():
        rest ^= poly << (rest.bit_length() - poly.bit_length())
    return (data << shift) | rest


def _finder(modules: list[list[bool | None]], row: int, col: int) -> None:
    """7×7 finder and separator."""
    n = len(modules)
    for r in range(-1, 8):
        if row + r < 0 or row + r >= n:
            continue
        for c in range(-1, 8):
            if col + c < 0 or col + c >= n:
                continue
            on_frame = (0 <= r <= 6 and c in (0, 6)) or (0 <= c <= 6 and r in (0, 6))
            in_core = 2 <= r <= 4 and 2 <= c <= 4
            modules[row + r][col + c] = on_frame or in_core


def _function_patterns(modules: list[list[bool | None]], version: int) -> None:
    n = len(modules)
    _finder(modules, 0, 0)
    _finder(modules, n - 7, 0)
    _finder(modules, 0, n - 7)

    positions = _ALIGN[version - 1]
    for row in positions:
        for col in positions:
            if modules[row][col] is not None:
                continue
            for r in range(-2, 3):
                for c in range(-2, 3):
                    edge = r in (-2, 2) or c in (-2, 2) or (r == 0 and c == 0)
                    modules[row + r][col + c] = edge

    for i in range(8, n - 8):
        if modules[i][6] is None:
            modules[i][6] = i % 2 == 0
        if modules[6][i] is None:
            modules[6][i] = i % 2 == 0


def _format_bits(ec: int, mask: int) -> int:
    # Format BCH poly 0x537, XOR mask 0x5412.
    return _bch((ec << 3) | mask, 0x537, 10) ^ 0x5412


def _place_format(modules: list[list[bool | None]], ec: int, mask: int, test: bool) -> None:
    n = len(modules)
    bits = 0 if test else _format_bits(ec, mask)
    for i in range(15):
        bit = (not test) and ((bits >> i) & 1) == 1
        if i < 6:
            modules[i][8] = bit
        elif i < 8:
            modules[i + 1][8] = bit
        else:
            modules[n - 15 + i][8] = bit
    for i in range(15):
        bit = (not test) and ((bits >> i) & 1) == 1
        if i < 8:
            modules[8][n - i - 1] = bit
        elif i < 9:
            modules[8][15 - i] = bit
        else:
            modules[8][15 - i - 1] = bit
    modules[n - 8][8] = not test  # always a dark module, light in the trial mask


def _place_version(modules: list[list[bool | None]], version: int, test: bool) -> None:
    n = len(modules)
    bits = 0 if test else _bch(version, 0x1F25, 12)
    for i in range(18):
        bit = (not test) and ((bits >> i) & 1) == 1
        modules[i // 3][i % 3 + n - 11] = bit
        modules[i % 3 + n - 11][i // 3] = bit


def _place_data(modules: list[list[bool | None]], data: list[int], mask: int) -> None:
    n = len(modules)
    mask_at = _MASKS[mask]
    direction = -1
    row = n - 1
    bit_index = 7
    byte_index = 0
    for col in range(n - 1, 0, -2):
        if col <= 6:
            col -= 1  # column 6 is taken by the timing pattern
        while True:
            for c in (col, col - 1):
                if modules[row][c] is None:
                    dark = False
                    if byte_index < len(data):
                        dark = ((data[byte_index] >> bit_index) & 1) == 1
                    if mask_at(row, c):
                        dark = not dark
                    modules[row][c] = dark
                    bit_index -= 1
                    if bit_index < 0:
                        byte_index += 1
                        bit_index = 7
            row += direction
            if row < 0 or row >= n:
                row -= direction
                direction = -direction
                break


def _penalty(modules: list[list[bool | None]]) -> int:
    """QR mask penalty; lower is better."""
    n = len(modules)
    grid = modules
    score = 0

    def run_penalty(lines: list[list[bool | None]]) -> int:
        total = 0
        for line in lines:
            run = 1
            for i in range(1, n):
                if line[i] == line[i - 1]:
                    run += 1
                else:
                    if run >= 5:
                        total += run - 2
                    run = 1
            if run >= 5:
                total += run - 2
        return total

    score += run_penalty(grid)  # type: ignore[arg-type]
    score += run_penalty([[grid[r][c] for r in range(n)] for c in range(n)])

    for r in range(n - 1):
        for c in range(n - 1):
            if grid[r][c] == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                score += 3

    pattern_a = (True, False, True, True, True, False, True, False, False, False, False)
    pattern_b = (False, False, False, False, True, False, True, True, True, False, True)
    for r in range(n):
        row = grid[r]
        for c in range(n - 10):
            window = tuple(row[c : c + 11])
            if window == pattern_a or window == pattern_b:
                score += 40
    for c in range(n):
        for r in range(n - 10):
            window = tuple(grid[r + k][c] for k in range(11))
            if window == pattern_a or window == pattern_b:
                score += 40

    dark = sum(cell is True for row in grid for cell in row)
    # +10 per 5% away from 50% dark.
    share = dark / (n * n)
    score += int(abs(share * 100 - 50) / 5) * 10
    return score


def qr_matrix(text: str, ec: str = "M") -> list[list[bool]]:
    """QR matrix: True is a dark module. ec is L, M, Q or H."""
    level = EC_BY_NAME[ec.upper()]
    payload = text.encode("utf-8")
    version = _choose_version(len(payload), level)
    codewords = _encode_bytes(payload, version, level)
    n = version * 4 + 17
    blank: list[list[bool | None]] = [[None] * n for _ in range(n)]
    _function_patterns(blank, version)

    best_mask = 0
    best_score: int | None = None
    for mask in range(8):
        trial = [row[:] for row in blank]
        _place_format(trial, level, mask, test=True)
        if version >= 7:
            _place_version(trial, version, test=True)
        _place_data(trial, codewords, mask)
        score = _penalty(trial)
        if best_score is None or score < best_score:
            best_score = score
            best_mask = mask

    _place_format(blank, level, best_mask, test=False)
    if version >= 7:
        _place_version(blank, version, test=False)
    _place_data(blank, codewords, best_mask)
    return [[cell is True for cell in row] for row in blank]


def qr_text(text: str, ec: str = "M") -> str:
    """Half-block text QR. Quiet zone 4; pad a light column if width is odd."""
    picture = render(qr_matrix(text, ec), color=False).rstrip("\n")
    lines = picture.splitlines()
    if lines and len(lines[0]) == len(lines) * 2 - 1:
        lines = [line + "█" for line in lines]
    return "\n".join(lines)


def render(matrix: list[list[bool]], border: int = 4, color: bool = True) -> str:
    """Terminal text; two vertical modules per character."""
    n = len(matrix)

    def is_light(row: int, col: int) -> bool:
        if row < 0 or col < 0 or row >= n or col >= n:
            return True
        return not matrix[row][col]

    glyphs = " ▀▄█"
    top = -border
    bottom = n + border
    if (bottom - top) % 2:
        bottom += 1

    lines: list[str] = []
    for row in range(top, bottom, 2):
        chars = []
        for col in range(-border, n + border):
            kind = is_light(row, col) + (is_light(row + 1, col) << 1)
            chars.append(glyphs[kind])
        line = "".join(chars)
        if color:
            line = "\x1b[40m\x1b[97m" + line + "\x1b[0m"
        lines.append(line)
    return "\n".join(lines) + "\n"

