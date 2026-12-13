# coding=utf8
## Copyright (c) 2020 Arseniy Kuznetsov
##
## This program is free software; you can redistribute it and/or
## modify it under the terms of the GNU General Public License
## as published by the Free Software Foundation; either version 2
## of the License, or (at your option) any later version.
##
## This program is distributed in the hope that it will be useful,
## but WITHOUT ANY WARRANTY; without even the implied warranty of
## MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
## GNU General Public License for more details.

import pytest
from mktxp.rsc.parser import RSCParser
from mktxp.rsc.middleware.scripts import ScriptExtractor
from mktxp.rsc.engine import RSCEngine


MOCK_SCRIPT_EXPORT = """
/system script
add name=ShortScript owner=admin source="/tool fetch url=https://example.com/test;"
add name="Medium Script" owner=admin source="/system/backup/cloud print;\\ndelay 2s;\\n/system/backup/cloud remove-file 0;\\n"
add name=ComplexScript owner=admin source="#\\_Script: ComplexScript.rsc\\r\\n:local testVar \\"my_val\\";\\r\\n:log info \\$testVar;\\n"
"""


def test_script_extraction_and_unescaping():
    parser = RSCParser()
    config = parser.parse(MOCK_SCRIPT_EXPORT)

    extractor = ScriptExtractor(enabled=True)
    processed_config = extractor.process(config)

    assert len(processed_config.extracted_scripts) == 3
    script_names = [s.name for s in processed_config.extracted_scripts]
    assert "ShortScript" in script_names
    assert "Medium Script" in script_names
    assert "ComplexScript" in script_names

    # Check unescaping of CRLF, variable escapes, and quotes
    complex_script = next(s for s in processed_config.extracted_scripts if s.name == "ComplexScript")
    assert '# Script: ComplexScript.rsc' in complex_script.source_code
    assert ':local testVar "my_val";' in complex_script.source_code
    assert ':log info $testVar;' in complex_script.source_code
    assert '\r' not in complex_script.source_code

    # Check parent section replaced with pointer notes
    cmds = processed_config.sections[0].commands
    assert len(cmds) == 3
    assert cmds[0].note_comment == "# Note: ShortScript script source is exported to ShortScript.rsc in this directory"
    assert cmds[1].note_comment == "# Note: Medium Script script source is exported to Medium Script.rsc in this directory"
    assert cmds[2].note_comment == "# Note: ComplexScript script source is exported to ComplexScript.rsc in this directory"


def test_script_extraction_disabled_leaves_inline():
    parser = RSCParser()
    config = parser.parse(MOCK_SCRIPT_EXPORT)

    extractor = ScriptExtractor(enabled=False)
    processed_config = extractor.process(config)

    assert len(processed_config.extracted_scripts) == 0

    cmds = processed_config.sections[0].commands
    assert len(cmds) == 3
    assert cmds[0].command == "add"
    assert "source" in cmds[0].params
    assert cmds[1].command == "add"
    assert "source" in cmds[1].params
    assert cmds[2].command == "add"
    assert "source" in cmds[2].params


def test_rsc_engine_split_script_modes(tmp_path):
    engine = RSCEngine()

    # 1. Default mode (extract_scripts=False): scripts stay inline in 03-system.rsc
    out_default = engine.split(
        raw_text=MOCK_SCRIPT_EXPORT,
        output_dir=str(tmp_path / "default"),
        extract_scripts=False
    )
    assert "03-system.rsc" in out_default
    assert "ShortScript.rsc" not in out_default
    assert "Medium Script.rsc" not in out_default
    assert "ComplexScript.rsc" not in out_default
    assert 'add name=ShortScript' in out_default["03-system.rsc"]
    assert 'add name="Medium Script"' in out_default["03-system.rsc"]
    assert 'add name=ComplexScript' in out_default["03-system.rsc"]

    # 2. Extracted mode (extract_scripts=True): scripts extracted into separate files
    out_extracted = engine.split(
        raw_text=MOCK_SCRIPT_EXPORT,
        output_dir=str(tmp_path / "extracted"),
        extract_scripts=True
    )
    assert "03-system.rsc" in out_extracted
    assert "ShortScript.rsc" in out_extracted
    assert "Medium Script.rsc" in out_extracted
    assert "ComplexScript.rsc" in out_extracted

    # Verify script object definitions are preserved with source="" and pointer notes underneath
    assert 'add name=ShortScript owner=admin source=""' in out_extracted["03-system.rsc"]
    assert 'add name="Medium Script" owner=admin source=""' in out_extracted["03-system.rsc"]
    assert 'add name=ComplexScript owner=admin source=""' in out_extracted["03-system.rsc"]
    assert "# Note: ShortScript script source is exported to ShortScript.rsc in this directory" in out_extracted["03-system.rsc"]
    assert "# Note: Medium Script script source is exported to Medium Script.rsc in this directory" in out_extracted["03-system.rsc"]
    assert "# Note: ComplexScript script source is exported to ComplexScript.rsc in this directory" in out_extracted["03-system.rsc"]


def test_script_metadata_and_permissions_preserved(tmp_path):
    raw_script = """
/system script
add comment="Maintenance Task" dont-require-permissions=yes name=CustomTask owner=admin policy=read,write,reboot source="/system logging info \\"Running maintenance...\\";"
"""
    engine = RSCEngine()
    out = engine.split(raw_text=raw_script, output_dir=str(tmp_path), extract_scripts=True)

    assert "CustomTask.rsc" in out
    assert out["CustomTask.rsc"].strip() == '/system logging info "Running maintenance...";'

    assert "03-system.rsc" in out
    sys_rsc = out["03-system.rsc"]
    assert 'add comment="Maintenance Task" dont-require-permissions=yes name=CustomTask owner=admin policy=read,write,reboot source=""' in sys_rsc
    assert '# Note: CustomTask script source is exported to CustomTask.rsc in this directory' in sys_rsc


def test_rsc_engine_split_prunes_stale_rsc_by_default(tmp_path):
    engine = RSCEngine()
    out_dir = tmp_path / "router"

    # Initial export with two scripts and wireguard
    initial_export = """
/system script
add name=KeepMe owner=admin source=":log info \\"keep\\";"
add name=DeleteMe owner=admin source=":log info \\"delete\\";"
/interface wireguard
add name=wg0 listen-port=13231
"""
    engine.split(raw_text=initial_export, output_dir=str(out_dir), extract_scripts=True)
    assert (out_dir / "KeepMe.rsc").is_file()
    assert (out_dir / "DeleteMe.rsc").is_file()
    assert (out_dir / "09-wireguard.rsc").is_file()
    assert engine.last_pruned_files == []

    # Add non-.rsc file and subdirectory that must never be touched
    readme = out_dir / "README.md"
    readme.write_text("keep me", encoding="utf8")
    subdir = out_dir / "notes.rsc"
    subdir.mkdir()

    # Re-export after removing DeleteMe script and wireguard section
    updated_export = """
/system script
add name=KeepMe owner=admin source=":log info \\"keep\\";"
"""
    engine.split(raw_text=updated_export, output_dir=str(out_dir), extract_scripts=True)

    assert (out_dir / "KeepMe.rsc").is_file()
    assert (out_dir / "03-system.rsc").is_file()
    assert not (out_dir / "DeleteMe.rsc").exists()
    assert not (out_dir / "09-wireguard.rsc").exists()
    assert engine.last_pruned_files == ["09-wireguard.rsc", "DeleteMe.rsc"]
    assert readme.is_file()
    assert subdir.is_dir()


def test_rsc_engine_split_no_prune_keeps_stale_files(tmp_path):
    engine = RSCEngine()
    out_dir = tmp_path / "router"

    initial_export = """
/system script
add name=KeepMe owner=admin source=":log info \\"keep\\";"
add name=OldScript owner=admin source=":log info \\"old\\";"
"""
    engine.split(raw_text=initial_export, output_dir=str(out_dir), extract_scripts=True)
    assert (out_dir / "OldScript.rsc").is_file()

    updated_export = """
/system script
add name=KeepMe owner=admin source=":log info \\"keep\\";"
"""
    engine.split(raw_text=updated_export, output_dir=str(out_dir), extract_scripts=True, prune=False)

    assert (out_dir / "KeepMe.rsc").is_file()
    assert (out_dir / "OldScript.rsc").is_file()
    assert engine.last_pruned_files == []


def test_rsc_engine_split_preserves_input_file_in_output_dir(tmp_path):
    engine = RSCEngine()
    input_file = tmp_path / "raw_export.rsc"
    raw = '/system script\nadd name=Active owner=admin source=":log info \\"ok\\";"\n'
    input_file.write_text(raw, encoding="utf8")

    stale = tmp_path / "Stale.rsc"
    stale.write_text("# old", encoding="utf8")

    engine.split(
        raw_text=raw,
        output_dir=str(tmp_path),
        extract_scripts=True,
        preserve_paths=[str(input_file)],
    )

    assert input_file.is_file()
    assert (tmp_path / "Active.rsc").is_file()
    assert not stale.exists()
    assert engine.last_pruned_files == ["Stale.rsc"]


def test_rsc_engine_split_empty_export_does_not_prune(tmp_path):
    engine = RSCEngine()
    existing = tmp_path / "01-base.rsc"
    existing.write_text("/interface bridge\n", encoding="utf8")

    emitted = engine.split(raw_text="   \n# only a comment\n", output_dir=str(tmp_path))

    assert emitted == {}
    assert existing.is_file()
    assert engine.last_pruned_files == []



