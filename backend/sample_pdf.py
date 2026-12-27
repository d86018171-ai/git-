"""Pure-Python PDF generator for DIVYAM demo & test samples.

Creates:
1. `sample_data/computer_networks_notes.pdf` — crisp 2-page text-based PDF
   covering OSI Model, TCP/UDP, IP/ICMP, DNS, and HTTP/HTTPS (aligned with
   Section 5.1 of the mini project report).
2. `sample_data/scanned_empty_sample.pdf` — valid 1-page PDF with no text
   layer for verifying Test Case 3 ("Scanned PDF without text").
"""

from __future__ import annotations

from pathlib import Path


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_pdf(pages_lines: list[list[tuple[str, int, bool]]], out_path: Path) -> Path:
    """Write a standards-compliant PDF with Helvetica / Helvetica-Bold fonts."""
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog_id = add_obj(b"")  # placeholder
    pages_id = add_obj(b"")    # placeholder
    font_reg_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    font_bold_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    page_ids: list[int] = []
    for lines in pages_lines:
        stream_parts: list[str] = ["BT"]
        y = 780
        for text, font_size, is_bold in lines:
            if not text:
                y -= int(font_size * 0.9)
                continue
            font_ref = "/F2" if is_bold else "/F1"
            stream_parts.append(f"{font_ref} {font_size} Tf")
            stream_parts.append(f"1 0 0 1 54 {y} Tm")
            stream_parts.append(f"({_pdf_escape(text)}) Tj")
            y -= int(font_size * 1.42)
            if y < 56:
                break
        stream_parts.append("ET")
        stream_bytes = "\n".join(stream_parts).encode("latin-1", errors="replace")

        content_id = add_obj(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        page_id = add_obj(
            (
                f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 595 842] "
                f"/Resources << /Font << /F1 {font_reg_id} 0 R /F2 {font_bold_id} 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    out.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(bytes(out))
    return out_path


def _wrap(text: str, width: int = 86) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        if len(cur) + len(w) + (1 if cur else 0) <= width:
            cur = f"{cur} {w}".strip()
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def generate_sample_pdfs(sample_dir: Path) -> tuple[Path, Path]:
    """Generate the demo Computer Networks PDF and the empty/scanned test PDF."""
    page1_raw = [
        ("Computer Networks Lecture Notes (B.Tech IT)", 16, True),
        ("Prepared for DIVYAM MCQ Generator Demo - KNIT Sultanpur", 10, False),
        ("", 10, False),
        ("Chapter 1: The OSI Reference Model", 13, True),
        (
            "The Open Systems Interconnection (OSI) reference model divides network communications "
            "into seven distinct conceptual layers defined by the International Organization for "
            "Standardization (ISO).",
            10,
            False,
        ),
        ("", 6, False),
        (
            "Physical Layer: Transmits raw unstructured bit streams over physical transmission media "
            "such as copper cabling, fiber optics, or radio frequency signals.",
            10,
            False,
        ),
        (
            "Data Link Layer: Manages node-to-node data transfer, error detection, flow control, "
            "and Media Access Control (MAC) framing using Ethernet switches.",
            10,
            False,
        ),
        (
            "Network Layer: Handles host-to-host packet routing across heterogeneous networks "
            "using logical Internet Protocol (IP) addressing and routing tables.",
            10,
            False,
        ),
        (
            "Transport Layer: Provides end-to-end communication between application processes using "
            "Transmission Control Protocol (TCP) and User Datagram Protocol (UDP).",
            10,
            False,
        ),
        (
            "Session Layer: Establishes, manages, and terminates communication sessions and "
            "synchronization checkpoints between software applications.",
            10,
            False,
        ),
        (
            "Presentation Layer: Performs data translation, character encoding, data compression, "
            "and cryptographic encryption such as Transport Layer Security (TLS).",
            10,
            False,
        ),
        (
            "Application Layer: Interacts directly with end-user software applications through "
            "protocols such as Hypertext Transfer Protocol (HTTP) and Domain Name System (DNS).",
            10,
            False,
        ),
        ("", 10, False),
        ("Chapter 2: Transport Protocols (TCP vs UDP)", 13, True),
        (
            "TCP provides reliable, ordered delivery of data using sequence numbers, "
            "acknowledgements, and automatic retransmission of lost segments.",
            10,
            False,
        ),
        (
            "TCP establishes a connection through a 3-way handshake sequence consisting of SYN, "
            "SYN-ACK, and ACK control messages.",
            10,
            False,
        ),
        (
            "UDP provides connectionless, low-latency, best-effort datagram delivery without "
            "connection setup, ordering guarantees, or acknowledgement packets.",
            10,
            False,
        ),
        (
            "Internet Control Message Protocol (ICMP) reports network delivery errors and supports "
            "diagnostic utilities such as ping and traceroute.",
            10,
            False,
        ),
    ]

    page2_raw = [
        ("Chapter 3: Domain Name System (DNS) and Web Protocols", 13, True),
        (
            "DNS translates human-readable domain names such as example.com into numerical IP "
            "addresses required for packet routing across the Internet.",
            10,
            False,
        ),
        (
            "DNS operates primarily over UDP on port 53 for standard name resolution lookups to "
            "minimize round-trip latency.",
            10,
            False,
        ),
        (
            "DNS uses TCP on port 53 for zone transfers between authoritative servers or when "
            "responses exceed 512 bytes.",
            10,
            False,
        ),
        (
            "Recursive DNS resolvers cache query responses according to the Time To Live (TTL) "
            "value configured inside each resource record.",
            10,
            False,
        ),
        ("", 8, False),
        ("Chapter 4: HTTP, HTTPS, and Network Security", 13, True),
        (
            "HTTP operates at the Application Layer over TCP on port 80 to transfer web pages, "
            "images, and structured JSON payloads between browsers and web servers.",
            10,
            False,
        ),
        (
            "HTTPS secures HTTP traffic using TLS encryption over TCP on port 443 to guarantee "
            "confidentiality, integrity, and server authentication.",
            10,
            False,
        ),
        (
            "Simple Mail Transfer Protocol (SMTP) handles outgoing electronic mail transmission "
            "between mail transfer agents across the Internet.",
            10,
            False,
        ),
        (
            "Secure Shell (SSH) provides encrypted remote command-line administration over TCP "
            "on port 22.",
            10,
            False,
        ),
        (
            "Address Resolution Protocol (ARP) resolves a known logical IP address into its "
            "corresponding physical MAC address inside a local area network.",
            10,
            False,
        ),
        (
            "Border Gateway Protocol (BGP) exchanges routing reachability information between "
            "autonomous systems on the global Internet.",
            10,
            False,
        ),
        (
            "Open Shortest Path First (OSPF) computes optimal internal routing paths inside an "
            "enterprise network using Dijkstra shortest-path algorithms.",
            10,
            False,
        ),
    ]

    def expand(raw_items: list[tuple[str, int, bool]]) -> list[tuple[str, int, bool]]:
        expanded: list[tuple[str, int, bool]] = []
        for text, size, bold in raw_items:
            if not text:
                expanded.append(("", size, bold))
            else:
                for line in _wrap(text, width=78 if size >= 12 else 88):
                    expanded.append((line, size, bold))
        return expanded

    notes_pdf = _build_pdf(
        [expand(page1_raw), expand(page2_raw)],
        sample_dir / "computer_networks_notes.pdf",
    )
    empty_pdf = _build_pdf(
        [[]],  # Valid PDF page with zero text layer (simulates scanned image-only PDF)
        sample_dir / "scanned_empty_sample.pdf",
    )
    return notes_pdf, empty_pdf


if __name__ == "__main__":
    sample_dir = Path(__file__).resolve().parent.parent / "sample_data"
    p1, p2 = generate_sample_pdfs(sample_dir)
    print(f"Generated: {p1} ({p1.stat().st_size} bytes)")
    print(f"Generated: {p2} ({p2.stat().st_size} bytes)")
