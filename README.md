# League Replay Watcher

A small Python CLI tool to download and launch League of Legends replays through the local League Client API.

The script connects to the running League of Legends client, reads the local LCU `lockfile`, downloads a `.rofl` replay file, scans the replay folder, and asks the client to launch the replay.

## Features

* Automatically detects the local League Client port and authentication token.
* Accepts both numeric game IDs and full Riot match IDs.
* Downloads replays into the League replay folder.
* Uses the expected `.rofl` filename format, such as `EUW1-7886191648.rofl`.
* Scans the replay folder before launching.
* Launches the replay directly through the League client.
* Supports a fallback download path through the LCU replay endpoint.
* Includes a `--force` option to redownload an existing replay.
* Includes a `--lockfile` option for custom League installation paths.

## Requirements

* Windows
* Python 3.10 or newer
* League of Legends client installed
* League of Legends client running before starting the script

Python dependencies:

```bash
pip install requests urllib3
```

## Usage

Start the League of Legends client first, then run:

```bash
python3 programme.py replay EUW1_7886191648
```

You can also use the dash format:

```bash
python3 programme.py replay EUW1-7886191648
```

Or only the numeric game ID:

```bash
python3 programme.py replay 7886191648
```

Using the full Riot match ID with the region prefix is recommended:

```bash
python3 programme.py replay EUW1_7886191648
```

## Command Format

```bash
python3 programme.py replay <replay_id>
```

Where `<replay_id>` can be:

```text
7886191648
EUW1_7886191648
EUW1-7886191648
```

## Options

### Force redownload

Redownload the replay even if a `.rofl` file already exists:

```bash
python3 programme.py replay EUW1_7886191648 --force
```

### Custom timeout

Change the timeout used by the fallback LCU download system:

```bash
python3 programme.py replay EUW1_7886191648 --timeout 120
```

### Custom lockfile path

Use this if League of Legends is installed in a non-standard location:

```bash
python3 programme.py replay EUW1_7886191648 --lockfile "C:\Path\To\League of Legends\lockfile"
```

## How It Works

The script first reads the League Client `lockfile`.

The `lockfile` contains the local port, authentication token, and protocol used by the running League client. It usually looks like this internally:

```text
LeagueClient:PID:PORT:PASSWORD:PROTOCOL
```

The script then connects to the local League Client API using:

```text
https://127.0.0.1:<port>
```

It retrieves the replay folder from the client, downloads the replay file, saves it as a `.rofl`, scans the replay folder, and launches the replay using the client.

## Replay File Naming

The script saves replay files using the League client naming style:

```text
<PLATFORM>-<GAME_ID>.rofl
```

Example:

```text
EUW1-7886191648.rofl
```

The default replay folder is usually:

```text
C:\Users\<YourUser>\Documents\League of Legends\Replays
```

## Example Output

```text
LCU detected: https://127.0.0.1:52574
Platform: EUW1
Game ID: 7886191648
Riot match ID: EUW1_7886191648
Replay folder: C:\Users\YourUser\Documents\League of Legends\Replays
Expected filename: EUW1-7886191648.rofl
Downloading replay from SGP: EUW1_7886191648
Target file: C:\Users\YourUser\Documents\League of Legends\Replays\EUW1-7886191648.rofl
Replay downloaded: C:\Users\YourUser\Documents\League of Legends\Replays\EUW1-7886191648.rofl
Replay scan: 204
Replay launch: 204

Command sent to the League client.
Replay file used: C:\Users\YourUser\Documents\League of Legends\Replays\EUW1-7886191648.rofl
```

## Troubleshooting

### `Lockfile not found`

Make sure the League of Legends client is open.

If the game is installed somewhere else, provide the lockfile manually:

```bash
python3 programme.py replay EUW1_7886191648 --lockfile "C:\Path\To\League of Legends\lockfile"
```

### `LCU error 401`

The authentication token is invalid.

Restart the League client and run the script again. The LCU token changes every time the client starts.

### `No .rofl file was created`

This can happen if:

* The replay is no longer available.
* The replay is not compatible with the current patch.
* The match ID is wrong.
* The platform prefix is wrong.
* The replay is not accessible from your region/account.

Try using the full Riot match ID instead of only the numeric game ID:

```bash
python3 programme.py replay EUW1_7886191648
```

### The replay file downloads but does not launch

Make sure:

* You are not in a lobby.
* You are not in champion select.
* You are not already in a game.
* The replay is compatible with the current League patch.
* The League client is still open.

You can also try running the command again after the `.rofl` file has been downloaded.

### `204` status code

A `204` status code is normal for some League Client API actions. It means the client accepted the command but did not return any response body.

## Security Notes

Do not share your League Client `lockfile`, local LCU token, or script output if it contains authentication details.

The script only connects to the local League client at:

```text
127.0.0.1
```

The authentication token is read from your local client session and changes when the client restarts.

## Disclaimer

This tool uses local League Client endpoints and replay-related services. It is intended for personal replay launching and automation experiments.

Replay availability depends on Riot’s replay system, the match region, and patch compatibility.
