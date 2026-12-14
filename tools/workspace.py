"""Shared paths and source inputs for building Alice and comparing releases."""

import io
import subprocess
import tarfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REV = "9266deaeffdd553f525b863ee0f1ca5936e5c6d0"


def stage_sources(repo, stage):
    data = subprocess.check_output(["git", "-C", repo, "archive", REV, "src", "vs2008"])
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(stage, filter="data")


def project_units(stage, module):
    xml = ET.parse(stage / "vs2008" / (module + ".vcproj"))
    tool = "/Tool[@Name='VCCLCompilerTool']"
    common = xml.find(".//Configuration[@Name='Release|Win32']" + tool)
    for node in xml.findall(".//File"):
        rel = node.get("RelativePath").replace("\\", "/")
        if not rel.endswith((".cpp", ".c")):
            continue
        props = common.attrib.copy()
        opt = node.find("FileConfiguration[@Name='Release|Win32']" + tool)
        if opt is not None:
            props.update(opt.attrib)
        yield rel, props
