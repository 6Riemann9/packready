# Five-minute offline rehearsal

Run each block in the same PowerShell window from the PackReady checkout with Python 3.11 or newer. Everything you create goes into a fresh temporary directory.

## Find a broken link

```powershell
$demo = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
$source = Join-Path $demo 'guide'
$copy = Join-Path $demo 'copy'
New-Item -ItemType Directory -Path $source
Set-Content "$source/index.md" '[Notes](field%20notes.md)' -Encoding ascii
python -m packready scan "$source" --fail-on blockers
```

Expect a blocked scan. Read `index.md:1` as the file and line to inspect. The missing target is `field notes.md` because `%20` represents a space. The first scan intentionally returns a nonzero exit code.

## Repair and pack

```powershell
Set-Content "$source/field notes.md" 'Lake' -Encoding ascii
python -m packready scan "$source"
python -m packready bundle "$source" "$demo/trip.zip"
python -m zipfile -e "$demo/trip.zip" "$copy"
python -m packready verify "$copy" "$copy/.packready/manifest.json"
```

The scan should now be clear with two local files. The ZIP sits beside `guide`, outside the source. Verification should report **2 of 2** matches against the manifest extracted with the files.

## Change just the copy

```powershell
Set-Content "$copy/field notes.md" 'Hill' -Encoding ascii
python -m packready verify "$copy" "$copy/.packready/manifest.json"
```

Expect **1 of 2** matches and `changed: field notes.md`. Lake and Hill have the same length, but SHA-256 checks the bytes. The manifest still records the original hash. The offline check stays clear because the link still works.

## Follow along in the dashboard

Create a folder named `guide` and save `[Notes](field%20notes.md)` on line 1 of `index.md`. Open that folder in PackReady and select the missing file to see the source line. Save `Lake` in `field notes.md` alongside the index and choose **Rescan**.

Choose **Export → Verified travel ZIP** and save beside the folder. Extract into a new folder named `copy`. With the original guide still open, choose **Compare copy** and select the folder containing the extracted index. Both files should match. Change Lake to Hill in the extracted notes, save and repeat **Compare copy** to see the changed file.
