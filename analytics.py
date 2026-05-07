import datetime
import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "database", "chatbot_knowledge.db")


def get_connection() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def print_top_unresolved_queries(limit: int = 10) -> None:
    """Print the top unresolved queries for manual review."""
    try:
        with get_connection() as con:
            rows = con.execute(
                """
                SELECT
                    query_text,
                    COUNT(*) AS occurrences,
                    AVG(confidence_score) AS avg_confidence,
                    MAX(timestamp) AS last_seen
                FROM unresolved_queries
                GROUP BY query_text
                ORDER BY occurrences DESC, last_seen DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        if not rows:
            print("No unresolved queries found.")
            return

        print("Top unresolved queries:")
        for idx, row in enumerate(rows, start=1):
            print(f"{idx}. {row['query_text']}")
            print(f"   Occurrences: {row['occurrences']}")
            print(f"   Avg confidence: {row['avg_confidence']:.3f}")
            print(f"   Last seen: {row['last_seen']}")
            print()
    except sqlite3.Error as e:
        print(f"[analytics] database error: {e}")


def export_unresolved_queries_csv(output_path: str, limit: int = 100) -> None:
    """Export unresolved queries summary to a CSV file."""
    try:
        with get_connection() as con:
            rows = con.execute(
                """
                SELECT
                    query_text,
                    COUNT(*) AS occurrences,
                    AVG(confidence_score) AS avg_confidence,
                    MAX(timestamp) AS last_seen
                FROM unresolved_queries
                GROUP BY query_text
                ORDER BY occurrences DESC, last_seen DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        if not rows:
            print("No unresolved queries found to export.")
            return

        import csv

        with open(output_path, "w", newline="", encoding="utf-8") as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow([
                f"Exported by analytics.py",
                f"limit={limit}",
                f"timestamp={datetime.datetime.utcnow().isoformat()}"
            ])
            writer.writerow(["query_text", "occurrences", "avg_confidence", "last_seen"])
            for row in rows:
                writer.writerow([
                    row["query_text"],
                    row["occurrences"],
                    f"{row['avg_confidence']:.3f}",
                    row["last_seen"],
                ])

        print(f"Exported {len(rows)} unresolved queries to {output_path}")
    except (sqlite3.Error, OSError) as e:
        print(f"[analytics] export error: {e}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Review unresolved bot queries.")
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Number of top unresolved queries to show or export.",
    )
    parser.add_argument(
        "--csv",
        dest="csv_path",
        default=None,
        help="Optional output CSV file path for exporting query data.",
    )
    args = parser.parse_args()

    if args.csv_path:
        export_unresolved_queries_csv(args.csv_path, args.limit)
    else:
        print_top_unresolved_queries(args.limit)
