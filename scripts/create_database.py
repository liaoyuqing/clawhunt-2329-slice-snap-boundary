"""Create the (empty) application database through an admin connection."""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

NAME_PATTERN = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default="clawhunt_2329")
    args = parser.parse_args()
    if not NAME_PATTERN.match(args.database):
        print("invalid database name")
        return 2
    admin_url = os.environ.get("IP_CLIP_ADMIN_DATABASE_URL")
    if not admin_url:
        print("set IP_CLIP_ADMIN_DATABASE_URL to a maintenance database such as postgres")
        return 2
    conninfo = admin_url.replace("postgresql+psycopg://", "postgresql://", 1)
    connection = psycopg.connect(conninfo, connect_timeout=10)
    connection.autocommit = True
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", (args.database,))
        if cursor.fetchone():
            print(f"database {args.database} already exists")
            return 0
        cursor.execute(f'CREATE DATABASE "{args.database}"')
        print(f"created database {args.database}")
    connection.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
