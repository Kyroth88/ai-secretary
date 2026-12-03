import re


_QUOTE_MARKERS = (
    re.compile(r"^\s*On .{1,240}\bwrote:\s*$", re.IGNORECASE),
    re.compile(r"^\s*>+"),
    re.compile(r"^\s*-{2,}\s*Original Message\s*-{2,}\s*$", re.IGNORECASE),
    re.compile(r"^\s*-{2,}\s*Forwarded message\s*-{2,}\s*$", re.IGNORECASE),
    re.compile(r"^\s*Begin forwarded message:\s*$", re.IGNORECASE),
    re.compile(r"^\s*From:\s+.+$", re.IGNORECASE),
)


def extract_new_reply_text(body: str) -> str:
    """Return the newly authored part of a reply, excluding quoted history."""
    lines = (body or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    new_lines = []
    for line in lines:
        if any(marker.search(line) for marker in _QUOTE_MARKERS):
            break
        new_lines.append(line)
    return "\n".join(new_lines).strip()
