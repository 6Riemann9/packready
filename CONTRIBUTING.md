# Contributing to PackReady

Start with a small example of something that breaks when a project moves. A useful contribution can be a format reader, a clearer recovery step, a reproducible test, or a fix for an existing finding.

- [Good first issues](https://github.com/Foxy9795/packready/labels/good%20first%20issue) have a small scope and a way to check the result.
- [Help wanted](https://github.com/Foxy9795/packready/labels/help%20wanted) includes projects that need a particular application or operating system.
- For a new idea, describe the project type, the smallest example and the outcome you want. A comment on an issue helps people avoid duplicating work.

## Start locally

Fork this repo and clone your fork. From the repository root on Python 3.11 or newer, run the following commands.

```sh
python -m unittest discover -s tests -v
python -m packready ui --sample
```

The core tests use temporary folders and the standard library. Some tests only apply to specific operating systems. No real cloud account or personal project is required.

## Add a reader

1. Look at [the existing readers](packready/readers.py). A reader receives decoded text and yields a `Reference` for each actual dependency. Keep disk access, network access and execution of project code out of readers.
2. Use the default `asset` kind for URL-style file references. Choose `path` for literal paths where `#` can be part of a filename, `link` for navigation, or `root` for project-relative assets. Preserve one-based line numbers when available.
3. Try a small example like this fictional format, where a line beginning with `clip=` names a local file.

```python
@reader("Clip list", ".cliplist")
def cliplist(text: str) -> Iterator[Reference]:
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith("clip=") and line[5:].strip():
            yield Reference(line[5:].strip(), number, "path")
```

4. Add a matching test to [test_readers.py](tests/test_readers.py). Include a valid example, a line to ignore and a tricky name. Use [test_scanner.py](tests/test_scanner.py) to exercise an actual temporary project with one present and one missing asset. Verify source locations and resolved counts.
5. Update the coverage table and describe any syntax that still needs a manual check. Keep fixtures tiny and invented. Leave real project paths, private URLs, media and personal data out of issues and commits.

## Find the right code

| Area | Files |
| --- | --- |
| Local file availability | [storage.py](packready/storage.py), [scanner.py](packready/scanner.py) |
| Word, Excel and PowerPoint packages | [office.py](packready/office.py), [test_office.py](tests/test_office.py) |
| Name resolution and fixes | [resolve.py](packready/resolve.py), [reasons.py](packready/reasons.py) |
| Travel copies | [bundle.py](packready/bundle.py), [manifest.py](packready/manifest.py) |
| Dashboard and offline export | [web/](packready/web), [ui.py](packready/ui.py), [report.py](packready/report.py) |
| Terminal interface | [cli.py](packready/cli.py) |

## Test the dashboard

Install optional test tools in a virtual environment. Use the same Playwright version as [CI](.github/workflows/tests.yml).

```sh
python -m pip install playwright==1.64.0
python -m playwright install chromium
python -m tools.browser_smoke
```

With Edge installed, use `python -m tools.browser_smoke --channel msedge --screenshots output/qa`. The smoke test supplies temporary paths at the native dialog boundary. It covers the browser, local server, real filesystem scans, ZIP, copy comparison and a saved report with the browser offline. For a dialog change, also choose and cancel a real folder on the target OS.

On Windows the optional standalone build uses `python -m pip install pyinstaller==6.19.0`, then `.\tools\build_windows.ps1` and `python -m tools.check_launcher .\dist\PackReady.exe` in PowerShell.

## Send a change

Create a branch on your fork, keep the changes focused, and open a pull request against `main`. Include the before and after behavior, how to reproduce it, and the tests you ran. If a check needs equipment you do not have, say which one. A draft with a specific question is welcome.
