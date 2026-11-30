"""Pure geometry helpers for a bounded capture raster."""


def frame_size(limit, source_size=None):
    """Fit portal dimensions into a square limit, rounded to even pixels."""
    try:
        w, h = map(int, source_size or ())
        if not (1 <= w <= 32768 and 1 <= h <= 32768):
            raise ValueError("invalid source dimensions")
    except (TypeError, ValueError, OverflowError):
        w, h = 16, 9
    longest = max(w, h)
    # Do not upscale known small outputs. Fallback 16:9 is an aspect, not a size.
    if (w, h) == (16, 9):
        longest = 16
        bound = limit
    else:
        bound = min(limit, longest)
    return (max(2, (w * bound // longest) // 2 * 2),
            max(2, (h * bound // longest) // 2 * 2))
