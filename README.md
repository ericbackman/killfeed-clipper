# Killfeed Clipper

Automatic clips for Valorant. Free and unofficial. Not made or endorsed by Riot Games. Use it at your own risk.

Turns your Valorant games into clips by itself. Open the game and recording starts. Close it, and your 3Ks, 4Ks, aces and won clutches are saved as clips. You can [change what gets clipped](#change-what-it-keeps).

It finds your kills by reading the kill feed in the video with Python and OpenCV. It doesn't ask for your Riot login, and it uses no API key and no AI service.

[![Three kills from round 12 of a real match, found by this tool and cut together for this page](docs/round-12-3k.gif)](docs/round-12-3k.mp4)

*A 3K it found by itself in a real match. The kills are cut together here. [Watch the whole 45-second clip](docs/round-12-3k.mp4) (no sound). All player names were covered with a separate script for this page; the tool doesn't hide names.*

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/how-it-works-dark.svg">
  <img src="docs/how-it-works-light.svg" alt="Valorant opens and OBS starts. You play and it records. Python cuts the clips and the game recordings are deleted.">
</picture>

## Install

You need Windows 10 or 11 and, at 1440p, about 170 GB of free space: up to 130 GB for the 10 games it keeps, plus 40 GB, because it won't record with less than that free. Keeping fewer games needs less. A 4K screen needs about twice as much.

**It deletes old recordings by itself.** Once a recording has been checked for clips and you have played 10 more matches, it is deleted for good, even if the tool missed a kill. Copy anything you want to keep to another folder. Clips are never deleted. You can change the number in `settings.bat`.

1. Click the green **Code** button at the top of this page, then **Download ZIP**.
2. Right-click the downloaded file and choose **Extract All**. Put the folder somewhere it can stay, such as Documents.
3. Open the folder and double-click **setup.bat**. Windows may show a "protected your PC" message because the file isn't signed. If you downloaded it from this page, choose **More info**, then **Run anyway**.

Setup downloads OBS Studio, some Python packages and, if you don't have it, Python (it accepts the Python and winget terms for you). It also starts a small background program, now and each time you sign in, that records whenever you open Valorant. It tells you when it's done.

## Use

Play Valorant, then close it. Your clips appear in `Videos\Valorant\Clips` a few minutes later. A 32-minute session took about 3 minutes.

The full recordings are in `Videos\Valorant`, one file for each time you open the game. Recordings and clips contain the game's picture and sound, not your microphone, Discord or music.

Recordings take about 12 GB an hour at 1440p. A 16-round match was 5.9 GB, and an hour with one 30-round match was 13.1 GB.

| To do this | Do that |
|---|---|
| Change what gets clipped or kept | Double-click `settings.bat` |
| Change a folder | Edit `config.toml` in Notepad, then run `setup.bat` again. Give recordings a folder of their own, because old ones in it are deleted |
| Stop automatic recording | Double-click `uninstall.bat` (your videos, this folder and the `OBS-Studio` folder stay) |
| Find out what went wrong | Open `watcher.log` (recording) or `clips.log` (clips) in the `OBS-Studio` folder in your user folder |

If a recording fails, a message appears after you close the game, never during it.

### Privacy

The tool uploads nothing and has no analytics. Recordings and clips can show other players' names and chat, and may include in-game voice chat. Before you post a clip, hide the names and check the sound. The log files can contain your Windows user name, so check them before you share them.

### Change what it keeps

Double-click **settings.bat** and answer three questions. Press Enter to leave an answer as it is.

- **How many kills make a clip?** Normally 3. Choose 1 to clip every kill, or 5 for aces only.
- **Clip the clutches you win?** Normally yes, however few kills they had.
- **How many games of full recordings stay on your PC?** Normally 10. A game takes about 6 to 13 GB, depending on how long it is. Older recordings are deleted for good; clips never are.

### Use it on any recording

The clip maker also works on its own, after setup:

```
.venv\Scripts\python clipper\make_clips.py "C:\path\to\recording.mkv"
```

It prints every round with your kills, then saves clips in a `Clips` folder next to the recording. Add `--report` to see the list without saving anything, or `--min-kills 2` to keep double kills too. Used this way, it ignores the answers you gave in `settings.bat`.

## How it works

| File | What it does |
|---|---|
| `setup.ps1` | Installs the clip maker and a separate portable OBS (checksum verified), and starts the watcher at sign-in |
| `recorder/watch.py` | Follows the game process, starts and stops OBS, cleans up old recordings |
| `recorder/change_settings.py` | Asks the questions in `settings.bat` and saves the answers |
| `recorder/configure_obs.py` | Writes the OBS profile and scene for your screen and graphics card |
| `recorder/stop_on_request.lua` | Runs inside OBS and stops the recording cleanly |
| `clipper/hud.py` | Reads the kill feed and score from one picture |
| `clipper/match.py` | Turns those readings into rounds, kills and highlights |
| `clipper/make_clips.py` | Cuts the clips, checks that they play, and marks the recording as done |

### How your kills are found

The tool looks at the top of the picture twice a second.

- **Whose kill is it?** A kill feed row is teal on your team's side and red on the enemy's, and Valorant outlines *you* in yellow. The tool looks for that outline, so it needs no name and no text recognition.
- **Spectating doesn't count.** When you're dead and watching a teammate, their kills have no yellow outline.
- **Which round?** The score is matched against pictures of the digits. A change in the score ends the round and tells who won it.
- **Clutches** come from counting deaths in the feed: four teammates down, you alive, round won.

It has been tried on two full matches:

| Match | Rounds | The player's kills | Kills found |
|---|---|---|---|
| 1 | 16 | 7 | 7 |
| 2 | 30 | 29 | 29 |

At first it found 27 of the 29 kills in the second match. After fixing the two misses, it found all 29 in the same recording. Both matches were used to develop the tool, so these numbers don't show how it does on a match it has never seen. The counts are totals, not a kill-by-kill check. Neither match had a 4K or an ace, so those are untested on real games.

Known limits: it expects the default teal, red and yellow colours, so a colour-blind mode for enemy highlights may not work. A teammate revived by Sage can make a round look like a clutch. Only 2560x1440 has been tried with real footage.

Some choices worth knowing:

- **A shutdown doesn't skip your clips.** Recordings that never got their clips are picked up at the next sign-in.
- **It checks that recording really started.** The watcher waits for a new file with data in it, and retries if OBS fails.
- **No open network port.** The watcher asks OBS to stop through a file instead of the OBS websocket server.
- **Deleting is cautious.** A recording can go only after the clipping step writes `<recording>.done.json` beside it and enough newer matches are finished (10 unless you change it). A missing or damaged marker protects the recording.
- **It doesn't play for you.** The watcher only looks for the game's name in the list of running programs. The picture comes from OBS's Game Capture, which attaches to the game's graphics. Riot hasn't approved this tool, and its anti-cheat, Vanguard, may stop OBS from capturing.

Tested on one PC so far: Windows 11, AMD RX 9070 XT, 2560x1440. NVIDIA, Intel and software encoding are chosen automatically but have not been tested.

## Development

Python 3.11 or newer. The recorder uses only the standard library; the clipper uses NumPy, OpenCV and the ffmpeg that comes with the imageio-ffmpeg package.

```
pip install -r requirements.txt pytest
python -m pytest
```

The tests draw their own pictures of the game's display, so they need no gameplay footage.

Built with Claude Code and tested on my own games.

## Licence

The code, text and diagrams are under the [MIT licence](LICENSE). The gameplay footage in `docs`, and anything else that belongs to Riot Games, is not. OBS Studio, Python and the Python packages are downloaded during setup and have their own licences. This project is not part of OBS Studio or made by the OBS Project.

Killfeed Clipper was created under Riot Games' "Legal Jibber Jabber" policy using assets owned by Riot Games. Riot Games does not endorse or sponsor this project.
