"""Copy the approved organization and repository secret batch directly into Keeper."""

import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

APPROVED_RECORDS = {
    "secrets/devops/isovalent/terraform-aws-talos": (
        "SLACK_BOT_TOKEN",
    ),
}
APPROVED_NAMES = {name for names in APPROVED_RECORDS.values() for name in names}


class RejectRedirect(HTTPRedirectHandler):
    """Keep credentials and request payloads on their original host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Api:
    def __init__(self, url, headers, name):
        endpoint = urlsplit(url)
        if endpoint.scheme != "https" or not endpoint.hostname or endpoint.username is not None:
            raise RuntimeError("Keeper requires an HTTPS endpoint without credentials in the URL.")
        self.url = url
        self.headers = headers
        self.name = name
        self.opener = build_opener(RejectRedirect())

    def request(self, method, path, *, payload=None, allow_missing=False):
        body = json.dumps(payload).encode() if payload is not None else None
        headers = {**self.headers, "Content-Type": "application/json"} if body else self.headers
        # The base URL is validated as HTTPS and redirects are blocked.
        request = Request(  # noqa: S310
            f"{self.url}/{path}", data=body, headers=headers, method=method
        )
        try:
            with self.opener.open(request, timeout=30) as response:
                content = response.read()
                return (json.loads(content) if content else {}), response.headers
        except HTTPError as error:
            if allow_missing and error.code == 404:
                return None, error.headers
            raise RuntimeError(f"{self.name} {method} returned HTTP {error.code}.") from None
        except (URLError, TimeoutError, json.JSONDecodeError):
            raise RuntimeError(f"{self.name} {method} did not return a usable response.") from None


def data_path(record):
    mount, name = record.split("/", 1)
    return f"v1/{mount}/data/{name}"


def read_record(keeper, record):
    response, _ = keeper.request("GET", data_path(record), allow_missing=True)
    if response is None:
        return {}, 0
    return response["data"]["data"], response["data"]["metadata"]["version"]


def import_values(keeper, source, apply):
    if set(source) != APPROVED_NAMES or any(not value for value in source.values()):
        raise RuntimeError("The workflow did not receive the full approved set of secret values.")

    writes = []
    for record, names in APPROVED_RECORDS.items():
        current, version = read_record(keeper, record)
        if any(name in current and current[name] != source[name] for name in names):
            raise RuntimeError(f"Keeper record {record} has one or more conflicting values.")
        additions = {name: source[name] for name in names if name not in current}
        print(f"Prepared {len(additions)} additions to {record}.")
        if additions:
            writes.append((record, version, {**current, **additions}))

    if not apply:
        print("Dry run completed.")
        return

    for record, version, data in writes:
        keeper.request(
            "POST", data_path(record), payload={"options": {"cas": version}, "data": data}
        )
    for record, names in APPROVED_RECORDS.items():
        verified, _ = read_record(keeper, record)
        if any(verified.get(name) != source[name] for name in names):
            raise RuntimeError(f"Keeper value verification failed at {record}.")
    print(f"Verified all {len(source)} approved secret values in Keeper.")


def main():
    keeper = Api(
        os.environ["IMPORT_KEEPER_URL"],
        {
            "X-Vault-Namespace": os.environ["IMPORT_KEEPER_NAMESPACE"],
            "X-Vault-Token": os.environ["IMPORT_KEEPER_TOKEN"],
        },
        "Keeper",
    )
    if sys.argv[1:] == ["--revoke"]:
        keeper.request("POST", "v1/auth/token/revoke-self")
        return
    source = {name: os.environ.get(f"SOURCE_SECRET_{name}") for name in APPROVED_NAMES}
    import_values(keeper, source, os.environ["IMPORT_APPLY"] == "true")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        sys.exit(str(error))
    except (KeyError, TypeError, ValueError):
        sys.exit("Migration configuration or API response was invalid.")
