# Changelog

## 3.3.0 — 2026-12-23

### Added
- **Your own films live apart from the kit.** A folder `template/src/proyectos/<project>/` with a `registro.tsx` is enough: the film shows up by itself in the studio and at render. The folder stays out of Git and of the shared ZIP, and the kit's own files are no longer edited to add a film.
- **`creation list | still | render`**: lists the films, draws several moments of a film in one go, renders one and runs the quality check right after (`--intended black,freeze,silence,no-audio` for what is meant).
- **`hyperframes <command>`** runs HyperFrames at the pinned version, without telemetry, with the browser the creation engine already has.
- **Three real-engine checks** in `tests/regression.py`: a drawing that enters the picture right after a frame where it was outside, a 3D model in the first frame of six new browser tabs, and HyperFrames working without downloading anything.

### Changed
- **Checking and rendering a film is faster on Windows.** Every direct call to the engine prepared the project again and copied all of `template/public`. The kit now prepares it once per state of the sources and links the media instead of copying them. Measured on the test machine: one still went from 13 s to 7.5 s, and six moments of a film from about 80 s to 8 s.
- **Newer pinned versions, tried on a copy first:** Remotion 4.0.550, React 19.3.1, React Three Fiber 9.8.2, GSAP 3.15.1, HyperFrames 0.10.36. 51 stills of 44 films were compared with the previous versions: 50 are the same, and the 51st is a frame where the 3D character was missing before. three stays at 0.180.0, because 0.187.0 changes the light of the scenes.
- `tests/regression.py` runs its two series at the same time, about 2 minutes in all, and `tests/tout.py` runs every unit test file at the same time.

### Fixed
- **A drawing could be missing from a single frame of a video.** Chrome skips what is outside the picture, and could forget a vector shape when it entered, because the renderer jumps from one frame to another. The quality check does not see one frame. The engine now draws the whole scene (`InfiniteCullRect`, available since Remotion 4.0.543): 0 damaged frames out of 1,080 on the film that showed it, against 2 passes out of 6 before.
- **A 3D character could be missing from the first frame drawn by each browser tab.** The capture was allowed before the model was drawn: 12 new tabs out of 24 without the robot before, 0 out of 24 now. Lottie animations had the same flaw.
- **Renders no longer fill the temporary folder.** The engine leaves copies of the clips there, several gigabytes in a day of work. Each render now has its own folder, emptied even after a failure.
- **The shared ZIP leaves out what assistants keep in the folder for themselves:** the copies of other assistants (`.agents/`, `.codex/`), and the working copies and personal settings of Claude Code (`.claude/worktrees/`, `.claude/settings.local.json`). A second session open on the kit put a whole second kit in the ZIP.
- **HyperFrames no longer downloads a browser without asking.** On first use it fetched its own (129 MB, 300 MB on disk), and the setup assistant did not mention it. It now uses the one of the creation engine: 300 frames compared, SSIM 0.9999. Its `check` no longer leaves a helper that locked the project's folder for five minutes on Windows.
- **A network change no longer ends a render.** Wi-Fi, a VPN or Docker coming or going also cuts the browser's local connections: the render is tried again as is.
- **A paid voice is priced before the yes, its library rate included.** A voice from the ElevenLabs library can carry its owner's rate, and the service's answer only counts characters: a voice billed at about 2.5 credits per character was announced at 1. `voice-cost` (free, `--voice-id` repeatable to compare) now reads the rate of each voice and gives the credits to approve. `voice --max-credits` (`max_credits=` in Python) refuses a call estimated above the approved figure, and no call is made when the price cannot be read. Right after the call, the real charge is read from the account history (`credits_billed_now`, `over_ceiling` if it went past) and the measured price of the voice is kept for the next estimates, until its owner changes the rate.

### Security
- `npm audit` finds nothing in the creation engine: `semver` 7.8.6 replaces the version Remotion asks for (GHSA-rfgr-cjwv-66j6). In the captions option, `filelock` goes to 4.5.0.

## 3.2.0 — 2026-11-17

### Added
- **Lyrics of a song, offline:** `transcribe --song` (also `--chanson`) hears a sung voice over music. The song is read several times without the speech filter, in short windows, and the stretches left empty are read again from other starting points. Each word carries the model's confidence and the share of readings that agree; doubtful words are written in brackets with what else was heard, in `<name>.paroles.txt`. The result is a draft to confirm with the person, not a text for the screen.

### Fixed
- **Sung verses no longer disappear without a word.** The ordinary transcription removes what is not speech and took singing for music: on a song, whole verses were missing and nothing said so. It now reports when it found few words for the length and points to `--song`.

  Measured on two real songs that are not in the repository (62 s and 30 s, Spanish): lyric words found went from 34 % to 70 % and from 20 % to 66 %, and no sung line is lost any more. About a third of the words heard are still wrong, and only half of those are flagged: the local model is small.

### Changed
- **The exact test computer no longer appears in the documentation.** The test report, the proofs and the README describe the kind of machine (a Windows 11 laptop with an entry-level NVIDIA card) instead of its processor, graphics cards, memory, disk and Windows build. `tests/rapport.py` now does this by itself for every new proof.
- **Lighter proof images:** the screenshots in `docs/` are compressed without loss (same pixels, about a quarter smaller).

### Removed
- Internal working notes that were of no use to someone using the kit: the starting audit, the master brief and the migration note.

## 3.1.0 — 2026-11-10

### Added
- **Setup assistant with a single way in.** It looks at the machine without changing anything, then proposes a table and installs only the elements you approve. It runs every engine, makes two test videos and reports READY, WARNING, FAILED or OPTIONAL. It also resumes an interrupted install, repairs, uninstalls inside the kit, and compares pinned versions with the latest ones without updating anything.
- **Treatments of a provided video:**
  - silence removal;
  - short clips;
  - reframing to another shape;
  - captions and translations;
  - chapters.

  One file per treatment, and a single final encode. The kit stops and asks when a reader's decision is needed.
- **Exact machine diagnostic:**
  - system and architecture;
  - processor and memory;
  - graphics cards and their memory;
  - free disk space;
  - versions of every tool;
  - conflicts;
  - hardware encoders, tested for real.
- **Central settings, install state and logs:** `kit.config.json`, `kit.config.local.json`, `kit-state.json` and `logs/`. Logs are written without keys or personal data.
- **Blender detection:** Blender is found outside the PATH, and the mascot script works with Blender 5.
- **Documentation:**
  - beginner guides in French (`LISEZ-MOI.md`) and Spanish (`LEEME.md`);
  - an English README;
  - a starter message in three languages;
  - `SECURITY.md`, `CONTRIBUTING.md` and `docs/TOKEN-ECONOMY.md`;
  - real-run evidence for the treatments and the assistant.

### Changed
- **Nothing installs silently any more.** Optional modules, engines and the design checker ask first.
- **A provided video is kept whole and in its own shape.** A request that was not understood is not executed, and a run that changes nothing answers `unchanged`.
- **New installers.** `instalar.ps1` and `instalar.sh` now launch the assistant; Python is installed only after a yes.
- **Fewer tokens per conversation.** Once the kit is installed, the setup skill is no longer loaded. Its maintenance part is read only when needed, and the old entry skill no longer competes with the router.

### Fixed
- A provided video was cut to 3.5 seconds and reported as delivered.
- Silence removal failed beyond about a hundred cuts, and sound drifted away from the picture after many cuts. Fixed and tested on a 20-minute video with 343 cuts.
- The Blender script failed on Blender 5.
- Proof files could carry paths of the machine that produced them into the package.

## 3.0 — 2026-11-03

First Universal Studio version. It was not published.

- **Core:** router, file inventory, validated manifest and quality check.
- **Creation:** Remotion compositions in 2D and 3D, and an interactive presentation.
- **Memory:** the kit learns the user's habits.
- **Modules:**
  - Opuscar film styles (66 styles);
  - video effects around a person;
  - local Kokoro voice and transcription;
  - design check;
  - ElevenLabs, as an option.
