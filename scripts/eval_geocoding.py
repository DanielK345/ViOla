"""Run the Hanoi geocoding benchmark against the configured provider chain.

    uv run python scripts/eval_geocoding.py --chain goong,gogoduk
    uv run python scripts/eval_geocoding.py --chain goong --alias   # gazetteer alias layer on
    uv run python scripts/eval_geocoding.py --chain gazetteer       # today's name-only gazetteer, offline

Needs the real API keys (GOONG_API_KEY, GEOCODER/GOGODUK_API_KEY) and network. Without them
the run stops with exit code 2 and prints EXTERNAL_BLOCKED: no number is produced from a
fake provider, because a top-1 measured on a fake says nothing about Goong or GoGoDuk.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from benchmarks.geocoding.scoring import load_cases, run_corpus, summarize, to_json  # noqa: E402
from src.backend.config import Settings  # noqa: E402
from src.backend.maps.providers.factory import get_geocoding_provider  # noqa: E402
from src.backend.services.place_search_service import canonical_place_name  # noqa: E402

KEY_FIELDS = {"goong": "goong_api_key", "gogoduk": "gogoduk_api_key"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chain", required=True, help="comma-separated, e.g. goong,gogoduk,nominatim")
    parser.add_argument("--alias", action="store_true", help="rewrite queries with the gazetteer alias layer first")
    parser.add_argument("--limit", type=int, default=0, help="only the first N cases (0 = all)")
    args = parser.parse_args()

    if args.chain.strip().lower() == "gazetteer":
        return _report(args, _gazetteer_search(), load_cases()[: args.limit or None])

    settings = Settings(geocoding_provider=args.chain, geocoding_cache_ttl_seconds=0)
    missing = [
        name.upper() + "_API_KEY"
        for name in (part.strip().lower() for part in args.chain.split(","))
        if name in KEY_FIELDS and not getattr(settings, KEY_FIELDS[name]).get_secret_value().strip()
    ]
    if missing:
        print(f"EXTERNAL_BLOCKED: missing {', '.join(missing)}; nothing was measured.", file=sys.stderr)
        return 2

    geocoder = get_geocoding_provider(settings)

    async def search(query: str) -> list[str]:
        text = query
        if args.alias and (canonical := canonical_place_name(query)):
            text = canonical if "hà nội" in canonical.lower() else f"{canonical}, Hà Nội"
        return [place.formatted_address for place in await geocoder.search(text, limit=5)]

    return _report(args, search, load_cases()[: args.limit or None])


def _gazetteer_search():  # type: ignore[no-untyped-def]
    """The gazetteer behind today's PlaceSearchService: names only, no coordinates, no network."""
    from src.backend.services.place_search_service import PlaceSearchService

    service = PlaceSearchService()

    async def search(query: str) -> list[str]:
        return [item["display_name"] for item in service.search(query, limit=5)]

    return search


def _report(args, search, cases) -> int:  # type: ignore[no-untyped-def]
    results = asyncio.run(run_corpus(search, cases, clock=time.perf_counter))
    out = ROOT / "reports" / "geocoding"
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{date.today().isoformat()}-{args.chain.replace(',', '+')}{'-alias' if args.alias else ''}.json"
    target.write_text(json.dumps(to_json(results), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summarize(results), ensure_ascii=False, indent=2))
    print(f"wrote {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
