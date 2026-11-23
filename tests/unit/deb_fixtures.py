"""Small real ar/tar fixtures, independent of host Debian tooling."""

import io
from pathlib import Path
import subprocess
import tarfile


def file(name, data=b"payload", mode=0o644):
    return {"name": name, "data": data, "mode": mode}


def link(name, target, hard=False):
    return {"name": name, "linkname": target,
            "type": tarfile.LNKTYPE if hard else tarfile.SYMTYPE}


def tar_bytes(entries, compression="xz"):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:" + ("" if compression == "zst" else compression)) as archive:
        for values in entries:
            entry = tarfile.TarInfo(values["name"])
            entry.mode = values.get("mode", 0o755)
            entry.type = values.get("type", tarfile.REGTYPE)
            entry.linkname = values.get("linkname", "")
            data = values.get("data", b"")
            entry.size = len(data) if entry.isfile() else 0
            archive.addfile(entry, io.BytesIO(data) if entry.isfile() else None)
    data = output.getvalue()
    if compression == "zst":
        try:
            from compression.zstd import compress
        except ImportError:
            return subprocess.run(["zstd", "-q", "-c"], input=data, capture_output=True,
                                  check=True).stdout
        return compress(data)
    return data


def ar_bytes(members):
    output = bytearray(b"!<arch>\n")
    for name, data in members:
        header = f"{name + '/':<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n"
        assert len(header) == 60
        output.extend(header.encode("ascii"))
        output.extend(data)
        if len(data) % 2:
            output.extend(b"\n")
    return bytes(output)


def make_deb(path, entries=None, compression="xz", package="example-app",
             architecture="all", extra_control=""):
    control = (f"Package: {package}\nVersion: 1.2.3\nArchitecture: {architecture}\n"
               "Description: Example application\n extended description\n" + extra_control).encode()
    extension = "." + compression if compression else ""
    members = [("debian-binary", b"2.0\n"),
               ("control.tar" + extension, tar_bytes([file("./control", control)], compression)),
               ("data.tar" + extension, tar_bytes(entries or [], compression))]
    path = Path(path)
    path.write_bytes(ar_bytes(members))
    return path
