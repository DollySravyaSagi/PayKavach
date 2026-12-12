"""Load PayKavach synthetic accounts, payments, and identifiers into Neo4j."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import pandas as pd
from neo4j import GraphDatabase


def load_graph(
    data_dir: Path = Path("data/processed"),
    uri: str = os.getenv("NEO4J_URI", "bolt://localhost:7687"),
    user: str = os.getenv("NEO4J_USER", "neo4j"),
    password: str = os.getenv("NEO4J_PASSWORD", "paykavach_demo_pass"),
    batch_size: int = 2000,
    max_payments: int = 50_000,
) -> None:
    users = pd.read_csv(data_dir / "users.csv")
    payments = pd.read_csv(data_dir / "payments.csv").tail(max_payments)
    identifiers = pd.read_csv(data_dir / "identifiers.csv")

    driver = GraphDatabase.driver(uri, auth=(user, password))
    with driver.session() as session:
        session.run("CREATE CONSTRAINT account_vpa IF NOT EXISTS FOR (a:Account) REQUIRE a.vpa IS UNIQUE")
        session.run("CREATE CONSTRAINT ident_key IF NOT EXISTS FOR (i:Identifier) REQUIRE i.key IS UNIQUE")

        # 1. Load Accounts
        acc_rows = users[["vpa", "bank", "account_age_days", "is_mule", "is_cashout", "is_reported"]].to_dict("records")
        for i in range(0, len(acc_rows), batch_size):
            session.run(
                """
                UNWIND $rows AS row
                MERGE (a:Account {vpa: row.vpa})
                SET a.bank = row.bank,
                    a.account_age_days = row.account_age_days,
                    a.is_mule = row.is_mule,
                    a.is_cashout = row.is_cashout,
                    a.is_reported = row.is_reported
                """,
                rows=acc_rows[i : i + batch_size],
            )

        # 2. Load Payments
        pay_rows = payments[["utr", "ts", "payer_vpa", "payee_vpa", "amount", "ptype", "scam_label"]].to_dict("records")
        for i in range(0, len(pay_rows), batch_size):
            session.run(
                """
                UNWIND $rows AS row
                MATCH (src:Account {vpa: row.payer_vpa})
                MATCH (dst:Account {vpa: row.payee_vpa})
                CREATE (src)-[:PAID {
                    utr: row.utr,
                    ts: row.ts,
                    amount: row.amount,
                    ptype: row.ptype,
                    scam_label: row.scam_label
                }]->(dst)
                """,
                rows=pay_rows[i : i + batch_size],
            )

        # 3. Load Identifiers
        id_edges = []
        for row in identifiers.itertuples(index=False):
            for prefix, col in (("IMEI", "imei"), ("IP", "ip_addr"), ("DEV", "device_id"), ("KYC", "kyc_hash")):
                val = getattr(row, col, None)
                if pd.notna(val) and str(val).strip():
                    id_edges.append({"vpa": row.entity_id, "key": f"{prefix}:{val}", "kind": prefix})

        for i in range(0, len(id_edges), batch_size):
            session.run(
                """
                UNWIND $rows AS row
                MATCH (a:Account {vpa: row.vpa})
                MERGE (id:Identifier {key: row.key})
                SET id.kind = row.kind
                MERGE (a)-[:USES]->(id)
                """,
                rows=id_edges[i : i + batch_size],
            )

    driver.close()
    print(f"Loaded {len(acc_rows)} accounts, {len(pay_rows)} payments, and {len(id_edges)} identifier links into Neo4j.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load PayKavach dataset into Neo4j")
    parser.add_argument("--data-dir", type=Path, default=Path("data/processed"))
    parser.add_argument("--max-payments", type=int, default=50_000)
    args = parser.parse_args()
    load_graph(data_dir=args.data_dir, max_payments=args.max_payments)
