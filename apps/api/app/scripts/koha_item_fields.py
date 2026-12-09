from app.core.config import get_settings
from app.integrations.koha.client import KohaClient
from app.integrations.koha.exceptions import KohaError, KohaResponseError


def main() -> None:
    settings = get_settings()
    if not settings.koha_base_url or not settings.koha_client_id:
        print("Koha is not configured")
        raise SystemExit(2)

    client = KohaClient(settings)
    try:
        body, _headers = client.get_json(
            "/items",
            {"_per_page": "1"},
            extra_headers={"x-koha-embed": "biblio"},
        )
    except KohaError as exc:
        print(type(exc).__name__)
        raise SystemExit(2) from exc

    if not isinstance(body, list) or not body or not isinstance(body[0], dict):
        print(KohaResponseError.__name__)
        raise SystemExit(2)

    first = body[0]
    keys = sorted(first.keys())
    print(f"keys: {','.join(keys)}")

    biblio = first.get("biblio")
    if isinstance(biblio, dict):
        biblio_keys = sorted(biblio.keys())
        print(f"biblio-keys: {','.join(biblio_keys)}")


if __name__ == "__main__":
    main()