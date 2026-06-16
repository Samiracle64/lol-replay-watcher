import argparse
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin

import requests
import urllib3


urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


LOCKFILE_PATHS = [
    Path(r"C:\Riot Games\League of Legends\lockfile"),
    Path(r"C:\Program Files\Riot Games\League of Legends\lockfile"),
    Path(r"C:\Program Files (x86)\Riot Games\League of Legends\lockfile"),
]


REGION_TO_PLATFORM = {
    "EUW": "EUW1",
    "EUN": "EUN1",
    "NA": "NA1",
    "BR": "BR1",
    "JP": "JP1",
    "KR": "KR",
    "LAN": "LA1",
    "LAS": "LA2",
    "OCE": "OC1",
    "TR": "TR1",
    "RU": "RU",
    "PBE": "PBE1",
}


@dataclass
class Lcu:
    base_url: str
    auth: tuple[str, str]
    lockfile: Path
    session: requests.Session


@dataclass
class ReplayId:
    platform: str | None
    game_id: str

    @property
    def riot_match_id(self) -> str:
        if not self.platform:
            raise ValueError("Unknown platform")
        return f"{self.platform}_{self.game_id}"

    @property
    def rofl_name(self) -> str:
        if not self.platform:
            return f"{self.game_id}.rofl"
        return f"{self.platform}-{self.game_id}.rofl"


def find_lockfile(custom_path: str | None = None) -> Path:
    if custom_path:
        path = Path(custom_path)
        if path.exists():
            return path
        raise FileNotFoundError(f"Lockfile not found: {path}")

    for path in LOCKFILE_PATHS:
        if path.exists():
            return path

    raise FileNotFoundError(
        "Lockfile not found. Start the League of Legends client, then run this script again.\n"
        "If LoL is installed elsewhere, use: --lockfile \"C:\\path\\to\\League of Legends\\lockfile\""
    )


def connect_lcu(custom_lockfile: str | None = None) -> Lcu:
    lockfile = find_lockfile(custom_lockfile)
    content = lockfile.read_text(encoding="utf-8").strip()

    # Format:
    # LeagueClient:PID:PORT:PASSWORD:PROTOCOL
    parts = content.split(":")
    if len(parts) < 5:
        raise RuntimeError(f"Invalid lockfile: {content}")

    _, _, port, password, protocol = parts[:5]

    session = requests.Session()
    base_url = f"{protocol}://127.0.0.1:{port}"

    return Lcu(
        base_url=base_url,
        auth=("riot", password),
        lockfile=lockfile,
        session=session,
    )


def lcu_request(lcu: Lcu, method: str, endpoint: str, **kwargs) -> requests.Response:
    url = endpoint if endpoint.startswith("http") else f"{lcu.base_url}{endpoint}"

    response = lcu.session.request(
        method=method,
        url=url,
        auth=lcu.auth,
        verify=False,
        timeout=30,
        **kwargs,
    )

    if response.status_code >= 400:
        raise RuntimeError(
            f"LCU error {response.status_code}\n"
            f"Endpoint: {endpoint}\n"
            f"Response: {response.text}"
        )

    return response


def parse_replay_id(value: str) -> ReplayId:
    """
    Accepts:
      7886191648
      EUW1_7886191648
      EUW1-7886191648
    """
    value = value.strip()

    match = re.match(r"^([A-Za-z0-9]+)[_-](\d+)$", value)
    if match:
        return ReplayId(
            platform=match.group(1).upper(),
            game_id=match.group(2),
        )

    match = re.match(r"^(\d+)$", value)
    if match:
        return ReplayId(
            platform=None,
            game_id=match.group(1),
        )

    raise ValueError(
        "Invalid replay ID. Use something like: 7886191648 or EUW1_7886191648"
    )


def infer_platform(lcu: Lcu) -> str:
    """
    If the user only provides the numeric game ID, try to detect the client platform.
    The most reliable option is still to pass the full ID, e.g. EUW1_XXXX.
    """
    try:
        response = lcu_request(lcu, "GET", "/lol-lobby/v1/parties/player")
        data = response.json()
        platform = data.get("platformId")
        if platform:
            return platform.upper()
    except Exception:
        pass

    try:
        response = lcu_request(lcu, "GET", "/riotclient/region-locale")
        data = response.json()
        region = data.get("region", "").upper()

        if region in REGION_TO_PLATFORM:
            return REGION_TO_PLATFORM[region]
    except Exception:
        pass

    raise RuntimeError(
        "Could not infer platform. Run again with a full ID, e.g. EUW1_7886191648"
    )


def get_replay_folder(lcu: Lcu) -> Path:
    response = lcu_request(lcu, "GET", "/lol-replays/v1/rofls/path")

    try:
        folder = response.json()
    except Exception:
        folder = response.text.strip().strip('"')

    replay_folder = Path(folder)
    replay_folder.mkdir(parents=True, exist_ok=True)

    return replay_folder


def find_existing_rofl(replay_folder: Path, replay: ReplayId) -> Path | None:
    patterns = []

    if replay.platform:
        patterns += [
            f"{replay.platform}-{replay.game_id}.rofl",
            f"{replay.platform}_{replay.game_id}.rofl",
        ]

    patterns += [
        f"{replay.game_id}.rofl",
        f"*{replay.game_id}*.rofl",
    ]

    seen = set()

    for pattern in patterns:
        for path in replay_folder.glob(pattern):
            if path in seen:
                continue

            seen.add(path)

            if path.is_file() and path.stat().st_size > 0:
                return path

    return None


def get_lcu_league_session_token(lcu: Lcu) -> str:
    response = lcu_request(lcu, "GET", "/lol-league-session/v1/league-session-token")
    token = response.json()

    if not isinstance(token, str) or not token:
        raise RuntimeError(f"Invalid league session token: {token}")

    return token


def get_sgp_base_url(lcu: Lcu) -> str:
    response = lcu_request(lcu, "GET", "/client-config/v2/namespace/lol.client_settings")
    settings = response.json()

    base_url = settings.get(
        "lol.client_settings.account_verification_edge.url",
        settings.get("lol.client_settings.league_edge.url"),
    )

    if not base_url:
        raise RuntimeError(
            "Could not find the SGP base URL in lol.client_settings."
        )

    return base_url


def download_rofl_via_sgp(
    lcu: Lcu,
    replay: ReplayId,
    output_path: Path,
    force: bool = False,
) -> Path:
    if output_path.exists() and output_path.stat().st_size > 0 and not force:
        print(f"Replay already exists: {output_path}")
        return output_path

    token = get_lcu_league_session_token(lcu)
    sgp_base_url = get_sgp_base_url(lcu)

    endpoint = f"/match-history-query/v3/product/LoL/matchId/{replay.riot_match_id}/infoType/replay"
    url = urljoin(sgp_base_url, endpoint)

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    print(f"Downloading replay from SGP: {replay.riot_match_id}")
    print(f"Target file: {output_path}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(".rofl.tmp")

    with requests.get(url, headers=headers, stream=True, timeout=90) as response:
        if response.status_code != 200:
            raise RuntimeError(
                f"SGP error {response.status_code}\n"
                f"URL: {url}\n"
                f"Response: {response.text[:2000]}"
            )

        first_chunk = next(response.iter_content(chunk_size=64 * 1024), b"")
        if not first_chunk:
            raise RuntimeError("SGP returned 200 but the response body is empty.")

        content_type = response.headers.get("Content-Type", "").lower()
        stripped = first_chunk.lstrip()

        if (
            "application/json" in content_type
            or "text/" in content_type
            or stripped.startswith(b"{")
            or stripped.startswith(b"[")
            or stripped.startswith(b"<")
        ):
            rest = b""
            for chunk in response.iter_content(chunk_size=64 * 1024):
                rest += chunk
                if len(rest) > 2000:
                    break

            text = (first_chunk + rest).decode("utf-8", errors="replace")
            raise RuntimeError(
                "SGP did not return a valid .rofl file.\n"
                f"Response: {text[:2000]}"
            )

        total = response.headers.get("Content-Length")
        total_int = int(total) if total and total.isdigit() else None

        downloaded = 0
        last_print = 0

        with tmp_path.open("wb") as file:
            file.write(first_chunk)
            downloaded += len(first_chunk)

            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue

                file.write(chunk)
                downloaded += len(chunk)

                if downloaded - last_print >= 5 * 1024 * 1024:
                    if total_int:
                        print(
                            f"  {downloaded / 1024 / 1024:.1f} / "
                            f"{total_int / 1024 / 1024:.1f} MB"
                        )
                    else:
                        print(f"  {downloaded / 1024 / 1024:.1f} MB")

                    last_print = downloaded

    if tmp_path.stat().st_size <= 0:
        raise RuntimeError("The temporary .rofl file is empty.")

    if output_path.exists():
        output_path.unlink()

    tmp_path.rename(output_path)

    print(f"Replay downloaded: {output_path} ({output_path.stat().st_size} bytes)")

    return output_path


def scan_replays(lcu: Lcu):
    response = lcu_request(lcu, "POST", "/lol-replays/v1/rofls/scan")
    print(f"Replay scan: {response.status_code}")


def watch_replay(lcu: Lcu, replay: ReplayId):
    response = lcu_request(
        lcu,
        "POST",
        f"/lol-replays/v1/rofls/{replay.game_id}/watch",
        json={
            "gameId": int(replay.game_id),
            "componentType": "replay-button_match-history",
        },
    )

    print(f"Replay launch: {response.status_code}")


def lcu_download_fallback(lcu: Lcu, replay: ReplayId):
    response = lcu_request(
        lcu,
        "POST",
        f"/lol-replays/v1/rofls/{replay.game_id}/download/graceful",
        json={
            "gameId": int(replay.game_id),
            "componentType": "replay-button_match-history",
        },
    )

    print(f"LCU download fallback: {response.status_code}")


def run_replay_command(args):
    lcu = connect_lcu(args.lockfile)
    replay = parse_replay_id(args.replay_id)

    if replay.platform is None:
        replay.platform = infer_platform(lcu)

    replay_folder = get_replay_folder(lcu)
    expected_path = replay_folder / replay.rofl_name

    print(f"LCU detected: {lcu.base_url}")
    print(f"Platform: {replay.platform}")
    print(f"Game ID: {replay.game_id}")
    print(f"Riot match ID: {replay.riot_match_id}")
    print(f"Replay folder: {replay_folder}")
    print(f"Expected filename: {replay.rofl_name}")

    existing = find_existing_rofl(replay_folder, replay)

    if existing and not args.force:
        print(f"Replay already found: {existing}")
        rofl_path = existing
    else:
        try:
            rofl_path = download_rofl_via_sgp(
                lcu=lcu,
                replay=replay,
                output_path=expected_path,
                force=args.force,
            )
        except Exception as sgp_error:
            print()
            print("SGP download failed.")
            print(str(sgp_error))
            print()
            print("Trying LCU fallback download...")

            lcu_download_fallback(lcu, replay)

            deadline = time.time() + args.timeout
            rofl_path = None

            while time.time() < deadline:
                found = find_existing_rofl(replay_folder, replay)
                if found:
                    rofl_path = found
                    break

                print(f"Waiting for *{replay.game_id}*.rofl in {replay_folder}")
                time.sleep(2)

            if rofl_path is None:
                raise RuntimeError(
                    "No .rofl file was created.\n"
                    "This probably means the replay is not available for this match, "
                    "not compatible with the current patch, or not accessible from your account/region.\n"
                    f"Checked folder: {replay_folder}\n"
                    f"Checked pattern: *{replay.game_id}*.rofl"
                )

    scan_replays(lcu)
    time.sleep(1)

    watch_replay(lcu, replay)

    print()
    print("Command sent to the League client.")
    print(f"Replay file used: {rofl_path}")


def main():
    parser = argparse.ArgumentParser(
        description="Download and launch a League of Legends replay through the LoL client."
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    replay_parser = subparsers.add_parser("replay", help="Download and launch a replay")
    replay_parser.add_argument(
        "replay_id",
        help="Example: 7886191648, EUW1_7886191648 or EUW1-7886191648",
    )
    replay_parser.add_argument(
        "--force",
        action="store_true",
        help="Download again even if the .rofl file already exists.",
    )
    replay_parser.add_argument(
        "--timeout",
        type=int,
        default=90,
        help="LCU fallback timeout in seconds. Default: 90.",
    )
    replay_parser.add_argument(
        "--lockfile",
        default=None,
        help="Manual path to the lockfile if LoL is not installed in a standard location.",
    )

    args = parser.parse_args()

    if args.command == "replay":
        run_replay_command(args)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nCancelled.")
        sys.exit(130)
    except Exception as error:
        print()
        print("ERROR:")
        print(error)
        sys.exit(1)
