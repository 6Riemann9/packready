# PackReady

Check a folder before leaving the network or moving to another computer. PackReady finds missing references, cloud-only files reported by Windows and assets that live outside the folder. View exactly where an issue starts and what to do next.

## Try it

Use Python 3.11 or newer. From this checkout run `python -m packready ui --sample`. On Windows, double-click `PackReady.cmd` and choose **Try a sample**. The sample deliberately includes missing dependencies.

## Command line

```sh
python -m packready scan ./project
python -m packready scan ./project --html trip.packready.html --json trip.packready.json --hash
python -m packready verify ./copy trip.packready.json
```

The scanner uses local metadata and static references. Scripts, installed software, and generated paths need their own offline test. The app uses the Python standard library and an optional native Tk folder picker.

## License

[MIT](LICENSE). The bundled [DM Sans](packready/web/DM-Sans-LICENSE.txt) and [Tabler icons](packready/web/Tabler-LICENSE.txt) retain their respective licenses.
