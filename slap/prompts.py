"""Interactive paste primitive (`read_paste`) with an injectable `read_line`
so tests can script input instead of driving a real TTY, plus the scaffold
placeholder PDF the doctor check compares against."""
from __future__ import annotations

PASTE_TERMINATOR = "<<<EOF>>>"


def read_paste(prompt: str, read_line=input) -> str:
    """Reads a multi-line paste terminated by a line containing only
    PASTE_TERMINATOR, not a blocking read-until-EOF. A real read-until-EOF
    (sys.stdin.read()) would consume the entire stdin stream, leaving
    nothing for any later input() prompt (Add another?, confirmations) to
    read — this works correctly for both a live terminal and piped/scripted
    input, and doesn't rely on TTY-specific Ctrl-D-per-read semantics."""
    print(f"{prompt} (end with a line containing only {PASTE_TERMINATOR}):")
    lines = []
    while True:
        try:
            line = read_line()
        except EOFError:
            break
        if line.strip() == PASTE_TERMINATOR:
            break
        lines.append(line)
    return "\n".join(lines)


def placeholder_pdf() -> bytes:
    """Smallest valid one-page PDF — a scaffold placeholder only, clearly
    meant to be replaced before a real send (doctor still passes with it in
    place, so a freshly scaffolded campaign doesn't show a false-negative). `slap.doctor.check_placeholder_resume` compares a campaign's
    `attachment_file` bytes against this EXACT constant to keep warning at
    `send` time for as long as the scaffold hasn't been replaced — both sides
    must stay byte-for-byte identical, which is the whole reason this lives
    in one shared place rather than being duplicated per caller."""
    return (
        b"%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\n"
        b"trailer<</Root 1 0 R>>\n%%EOF"
    )
