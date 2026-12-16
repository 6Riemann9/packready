# Reading a PackReady result

## What the numbers mean

- **Files** counts inventoried files, including entries marked unavailable. Folder contents that could not be listed have unknown size and count.
- **Local** counts files the operating system reports as present. A normal scan reads supported source files and inventories other assets by metadata. Hashing reads the contents of every included local file.
- **Sources** counts successfully parsed files. A folder with no supported sources has inventory coverage only.
- **References** counts the individual dependency occurrences the readers recognized. Two notes that need one missing map produce two references and one grouped finding. Each finding retains up to 40 distinct source locations.
- **Web links skipped** counts ordinary remote navigation. An embedded remote image is a dependency, even if it happens to be in your browser cache. PackReady never tries to fetch it.

## Coverage boundaries

| Check | Scope and known gaps |
| --- | --- |
| Cloud files | On Windows, PackReady checks offline and recall attributes plus available Cloud Files placeholder state. It skips files flagged as unavailable and does not enumerate flagged folders. Providers and operating systems vary. On macOS and Linux there is no provider-specific hydration check. Use a fully downloaded local folder before hashing or packing. |
| Folders | Choose a local project folder. Windows network paths and mapped network drives are rejected. Unix mounts can look like local directories. Links, junctions and unrecognized special files are skipped. Close editors and pause file changes while packing. |
| Static references | PackReady handles common syntax in the [supported formats](../README.md#what-it-checks), including `url(...)` and quoted paths in CSS `image-set(...)` (excluding dynamic `var(...)` expressions, unquoted non-`url()` paths, and runtime resolution filtering). It does not run scripts, render a site, interpret notebook code, or discover every plug-in dependency. Absolute references and sites served from a custom root deserve a manual check. |
| Office | For `.pptx`, `.pptm`, `.ppsx`, `.ppsm`, `.docx`, `.docm`, `.xlsx` and `.xlsm`, PackReady checks external package relationships and the presence of selected embedded media. It follows [Office packaging rules](https://learn.microsoft.com/dotnet/api/system.io.packaging.packagerelationship.targetmode) for relative external targets. A part like `ppt/slides/slide3.xml` identifies the source inside the file and may differ from its current slide number. Macros, formulas, data connections and individual media contents are outside the check. Encrypted documents, packages over 512 MiB and excessive relationship metadata need manual review. |
| Encodings and size | Text readers accept UTF-8 with an optional BOM and UTF-16 with a BOM. Sources over 4 MiB and exceptionally long lines in Markdown, CSS or web pages need review. An inventory is limited to 100,000 visited entries and 100,000 dependency or navigation references. The JSON import limit is 128 MiB. |
| Other formats | Photos, PDFs, binary scenes and other assets can be inventoried and hashed. Some opaque editing projects such as Blender and Premiere trigger a manual check. Use the editor's own collection or packing feature where applicable. |

## What gets left out

By default the scanner skips `.git`, `.hg`, `.svn`, `.venv`, `node_modules`, `__pycache__`, `.pytest_cache`, `.ruff_cache`, `.mypy_cache`, `.packready`, `.DS_Store`, `Thumbs.db`, and names ending in `.packready.json` or `.packready.html`. A skipped directory counts as one exclusion. Its files are never counted individually.

CLI patterns are case-sensitive. Use forward slashes, put patterns in quotes and repeat `--exclude` as needed. A pattern without a slash matches names at any depth. A trailing slash restricts it to directories. Patterns with internal slashes match the project-relative path using Python's `fnmatchcase`, where `*` may span slashes. Exclusions apply independently of `.gitignore`.

## Travel ZIP and copy verification

Check the inventory first. Hidden files, original media and drafts are included unless excluded. ZIPs are unencrypted. The manifest contains file paths and hashes. A ZIP preserves file bytes and relative names, and omits empty folders, file permissions and timestamps. Save a separate backup if your workflow needs those.

The exporter checks the included files again and reads back the written archive. It rejects known filename collisions, missing inputs and unsafe-to-copy entries. It cannot freeze a live directory. Avoid editing files or changing sync state during a scan. A file that changes after being read may already differ from a successful snapshot.

After copying, compare with a trusted original or a separately saved hash report. A match means the included paths and file contents agree. You may still need fonts, installed applications, codecs, local service data or network access at runtime. Keep a copy of anything vital and run a disconnected rehearsal before travelling.
