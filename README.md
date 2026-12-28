# Valorant Clips

Records your Valorant games by itself. Open the game and recording starts; close it and the recording is saved.

**In progress:** finding your multikills and clutches in the recording and cutting them into clips.

## Install

You need Windows 10 or 11 and about 100 GB of free space.

1. Click the green **Code** button at the top of this page, then **Download ZIP**.
2. Right-click the downloaded file and choose **Extract All**. Put the folder somewhere it can stay, such as Documents.
3. Open the folder and double-click **setup.bat**. If Windows shows a "protected your PC" message, choose **More info**, then **Run anyway**.
4. Type your Valorant name when it asks.

Setup downloads what it needs and tells you when it's done.

## Use

Play Valorant. Recordings are saved in `Videos\Valorant`, one file for each time you open the game. They contain the game's picture and sound, not your microphone, Discord or music.

A 32-minute session at 1440p takes about 5.5 GB.

| To do this | Do that |
|---|---|
| Change a setting | Edit `config.toml` in Notepad, then run `setup.bat` again |
| Stop automatic recording | Double-click `uninstall.bat` (your recordings stay) |
| Find out why something didn't record | Open `watcher.log` in the `OBS-Studio` folder in your user folder |

If a recording fails, a message appears after you close the game, never during it.

## How it works

```mermaid
flowchart LR
    A[Valorant opens] --> B[OBS starts recording]
    B --> C[Valorant closes]
    C --> D[Recording is saved]
    D --> E[Clips are cut<br/>in progress]
    E --> F[Old recordings<br/>are deleted]
```

| File | What it does |
|---|---|
| `setup.ps1` | Installs a separate portable OBS (checksum verified) and starts the watcher at sign-in |
| `recorder/watch.py` | Follows the game process, starts and stops OBS, cleans up old recordings |
| `recorder/configure_obs.py` | Writes the OBS profile and scene for your screen and graphics card |
| `recorder/stop_on_request.lua` | Runs inside OBS and stops the recording cleanly |

Some choices worth knowing:

- **It checks that recording really started.** The watcher waits for a new file with data in it, and retries if OBS fails.
- **No open network port.** The watcher asks OBS to stop through a file instead of the OBS websocket server.
- **Deleting is cautious.** A recording can go only after the clipping step writes `<recording>.done.json` beside it and at least 10 newer matches are finished. A missing or damaged marker protects the recording. Until the clipping step exists, nothing is deleted.
- **It stays out of the game.** The watcher only looks for the game's name in the list of running programs. The picture comes from OBS's own game capture.

Tested on one PC so far: Windows 11, AMD RX 9070 XT, 2560x1440. NVIDIA, Intel and software encoding are chosen automatically but have not been tested.

## Development

The recorder uses only the Python standard library (3.11 or newer).

```
python -m unittest discover -s tests
```

## Licence

[MIT](LICENSE). OBS Studio is downloaded from its own releases and has its own licence. This project is not affiliated with or endorsed by Riot Games.
