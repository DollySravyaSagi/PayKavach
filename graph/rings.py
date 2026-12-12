"""Module 4 — Scam-ring clustering, operator ranking, and signed PDF dossiers."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path

import networkx as nx
import pandas as pd
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def links_from_identifiers(identifiers_df: pd.DataFrame) -> list[tuple[str, str]]:
    """Build bipartite (entity_id, typed_identifier) edges from identifiers.csv."""
    links: list[tuple[str, str]] = []
    for row in identifiers_df.itertuples(index=False):
        ent = row.entity_id
        for prefix, col in (("IMEI", "imei"), ("IP", "ip_addr"), ("DEV", "device_id"), ("KYC", "kyc_hash")):
            val = getattr(row, col, None)
            if pd.notna(val) and str(val).strip():
                links.append((ent, f"{prefix}:{val}"))
    return links


def find_rings(links: list[tuple[str, str]]) -> tuple[list[set], list[list[tuple[str, float]]]]:
    """Cluster linked entities/identifiers with Louvain and rank likely operators."""
    g = nx.Graph()
    g.add_edges_from(links)
    if g.number_of_nodes() == 0:
        return [], []

    rings = nx.community.louvain_communities(g, seed=42)
    ranked: list[list[tuple[str, float]]] = []
    for ring in rings:
        sub = g.subgraph(ring)
        bc = nx.betweenness_centrality(sub)
        # Keep account/complaint nodes first if mixed with identifier tokens
        account_scores = [
            (node, round(score, 4))
            for node, score in bc.items()
            if not any(node.startswith(p) for p in ("IMEI:", "IP:", "DEV:", "KYC:"))
        ]
        if not account_scores:
            account_scores = [(node, round(score, 4)) for node, score in bc.items()]
        ranked.append(sorted(account_scores, key=lambda kv: -kv[1])[:5])
    return rings, ranked


def generate_dossier_pdf(
    ring_id: str,
    accounts: list[str],
    identifiers: list[str],
    linked_complaints: list[str],
    total_traced: float,
    timeline: list[str],
    out_path: Path,
) -> dict:
    """Render an evidence dossier PDF and return its path + SHA-256 hash."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    c = canvas.Canvas(str(out_path), pagesize=A4)
    width, height = A4
    y = height - 50

    def _line(text: str, font: str = "Helvetica", size: int = 10, gap: int = 15) -> None:
        nonlocal y
        if y < 60:
            c.showPage()
            y = height - 50
        c.setFont(font, size)
        c.drawString(45, y, text[:105])
        y -= gap

    _line(f"PayKavach Evidence Dossier — {ring_id}", font="Helvetica-Bold", size=14, gap=22)
    _line(f"Generated: {generated_at}", size=9, gap=14)
    _line(f"Total Traced Amount: INR {total_traced:,.2f}", font="Helvetica-Bold", size=11, gap=20)

    _line("Linked Complaints:", font="Helvetica-Bold", size=11, gap=16)
    for comp in linked_complaints:
        _line(f"  - {comp}")

    _line("Suspected Accounts (ranked):", font="Helvetica-Bold", size=11, gap=16)
    for acc in accounts[:15]:
        _line(f"  - {acc}")

    _line("Shared Identifiers:", font="Helvetica-Bold", size=11, gap=16)
    for ident in identifiers[:15]:
        _line(f"  - {ident}")

    _line("Timeline:", font="Helvetica-Bold", size=11, gap=16)
    for event in timeline[:15]:
        _line(f"  - {event}")

    c.save()

    sha256 = hashlib.sha256(out_path.read_bytes()).hexdigest()
    return {"ring_id": ring_id, "path": str(out_path), "sha256": sha256, "generated_at": generated_at}
