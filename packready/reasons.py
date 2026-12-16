"""Issue descriptions and local fixes shared by the dashboard and CLI."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Reason:
    title: str
    detail: str
    action: str
    severity: str = "blocker"


REASONS = {
    "missing": Reason(
        "Missing file",
        "A project file points here, but this path was absent from the scan.",
        "Restore the file at this path or update the reference to an existing copy.",
    ),
    "attachment": Reason(
        "Missing attachment",
        "A notebook cell references an attachment it does not contain.",
        "Reattach the image to that Markdown cell or link to a local file.",
    ),
    "cloud": Reason(
        "Cloud only",
        "Windows reports that some or all of this item is unavailable locally.",
        "In File Explorer, select Always keep on this device or your provider’s offline option. "
        "Wait for sync to finish, then scan again.",
    ),
    "external": Reason(
        "Outside folder",
        "The path is absolute or leaves this project. It may break on another computer.",
        "Copy the asset into the project and update its reference to use a relative path.",
    ),
    "remote": Reason(
        "Needs internet",
        "A linked asset uses a network address. PackReady never requests it.",
        "If you have permission, save a local copy and update the reference. Check the result offline.",
    ),
    "directory": Reason(
        "Expected a file",
        "This asset reference points to a directory.",
        "Update the reference to include the asset’s filename.",
    ),
    "link": Reason(
        "Filesystem link",
        "This link or junction may point outside the project. Its contents were skipped.",
        "Check the destination and bring any required files into the folder before travelling.",
        "review",
    ),
    "case": Reason(
        "Case mismatch",
        "The spelling differs from the name stored on disk. A case-sensitive system may reject it.",
        "Match the capitalization of every folder and filename in the reference to the on-disk path.",
        "review",
    ),
    "ambiguous": Reason(
        "Ambiguous path",
        "The link has multiple possible destinations.",
        "Use a more specific path and match the filename’s capitalization.",
        "review",
    ),
    "unknown": Reason(
        "Could not inspect",
        "A permission error, special file or unsupported placeholder prevented inspection.",
        "Check local availability and permissions, then rescan.",
        "review",
    ),
    "excluded": Reason(
        "Skipped dependency",
        "A reference points into a folder or file excluded from this scan.",
        "Check whether this asset is needed and include it in the next scan.",
        "review",
    ),
    "unreadable": Reason(
        "Cannot read source",
        "The reader could not parse this file or confirm a stable copy.",
        "Check that the file is complete, uses a supported encoding and is not being modified.",
        "review",
    ),
    "large": Reason(
        "Source too large",
        "This source exceeded the static analysis limit. Its dependencies were not inspected.",
        "Review this source separately, especially embedded paths and links.",
        "review",
    ),
    "office": Reason(
        "Cannot inspect Office links",
        "The document is encrypted, incomplete, unsupported or over the metadata limits.",
        "Open a local copy in the original app and review any linked files and media.",
        "review",
    ),
    "media": Reason(
        "Missing embedded media",
        "The document refers to an embedded part that is missing from the package.",
        "Restore a complete copy of the document, or reinsert the missing media in its original app.",
    ),
    "opaque": Reason(
        "Check in original app",
        "This project format may store external references that PackReady cannot inspect.",
        "Use the app’s missing-file or packaging tools and test the copy with the network disconnected.",
        "review",
    ),
    "base": Reason(
        "Custom web base",
        "An HTML base element can change where relative URLs point.",
        "Verify these paths in the browser you plan to use offline.",
        "review",
    ),
    "wavefront_options": Reason(
        "Unsupported Wavefront texture options",
        "This texture map uses options, so PackReady did not check the texture path.",
        "Open the material in your 3D app and check that the texture is available offline.",
        "review",
    ),
    "dynamic": Reason(
        "Generated path",
        "A template, sequence or custom URI needs a runtime check.",
        "Open the project in its original app and confirm the generated files are available.",
        "review",
    ),
    "removable": Reason(
        "Removable drive",
        "Windows reports that the selected project is on removable storage.",
        "Bring the drive or verify a copy on the laptop’s local disk.",
        "review",
    ),
    "limit": Reason(
        "Partial scan",
        "The scan reached a resource limit. Some items were not checked.",
        "Scan smaller subfolders or explicitly exclude generated files and try again.",
        "review",
    ),
    "unstable": Reason(
        "File changed",
        "This file changed or became unavailable while the scan was reading it.",
        "Wait for edits and syncing to finish, then run another scan.",
        "review",
    ),
}
